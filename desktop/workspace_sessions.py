"""W2 durable-chat adapter for the shared single session; W3 adds concurrency."""
from pathlib import Path
import sqlite3

from desktop.core import Phase, TERMINAL


class WorkspaceSessions:
    """ApplicationController mixin; selection cannot change an active turn target."""

    @property
    def busy(self):
        return (self.session.phase in (Phase.WORKING, Phase.APPROVAL)
                or self.real_backend.inflight or bool(self.real_backend.callbacks))

    @property
    def current_chat(self):
        return self.history.chat(self.chat_id) if self.chat_id else None

    def _workspace_failure(self, message):
        self.workspace_error = str(message)
        if self.debug:
            self.debug.statusBar().showMessage(self.workspace_error)
        self.changed.emit()
        return False

    def _can_change_chat(self):
        if self.busy or (self.debug and self.debug._virtual_held):
            return self._workspace_failure("Finish or stop the current turn and release held keys before changing chats.")
        if self.history_error:
            return self._workspace_failure(self.history_error)
        return True

    def create_chat(self, directory, title, backend="real"):
        if not self._can_change_chat():
            return False
        try:
            project = self.history.project(directory)
            identity = self.history.create_chat(project['id'], title, backend)
            self.history_revision += 1
            self.select_chat(identity)
            return identity
        except (sqlite3.Error, OSError, ValueError) as exc:
            return self._workspace_failure(exc)

    def select_chat(self, identity):
        if not self._can_change_chat():
            return False
        try:
            chat = self.history.chat(identity)
            self.flush_history()
            self.real_backend.close()
            self.real_backend.restore_thread(chat['thread_id'] if chat['backend'] == 'real' else None)
            self.debug._forget_presentation()
            self._active_turn = None
            self._saved_thread_id = chat['thread_id']
            self.chat_id = identity
            for slot, assigned in self.history.slots().items():
                if assigned == identity:
                    self.selected_slot = slot
                    self.history.set_preference('selected_slot', slot)
            if self.workspace:
                self.workspace.sandbox_picker.setCurrentIndex(0)
            self.mode = chat['backend']
            self.session.project = chat['directory']
            self.session.phase = Phase.IDLE
            self.session.prompt = ''
            self.session.request = None
            self.session.presented = None
            self.session.output = ''
            self.session.outcome = ''
            turns = self.history.turns(identity)
            if turns and chat['backend'] == 'real' and not chat['thread_id'] and not chat['readonly_reason']:
                reason = 'No durable Codex thread was saved. History is read-only; create a new chat.'
                self.history.update_chat(identity, readonly_reason=reason)
            if turns:
                self.session.prompt = turns[-1]['prompt']
                self.session.output = turns[-1]['output']
                self.session.outcome = turns[-1]['outcome']
            self.history.set_preference('selected_chat', identity)
            self.debug.mode_picker.blockSignals(True)
            self.debug.mode_picker.setCurrentIndex(self.debug.mode_picker.findData(self.mode))
            self.debug.mode_picker.blockSignals(False)
            self.debug.sandbox_picker.setCurrentIndex(0)  # selection/startup always read-only
            self.debug.prompt_edit.blockSignals(True)
            self.debug.prompt_edit.setPlainText(chat['draft'])
            self.debug.prompt_edit.blockSignals(False)
            self.debug.setWindowTitle(f"Keybow Codex • Debug • {chat['title']}")
            self.debug.statusBar().showMessage(f"Debug Mode · Chat: {chat['title']} · Legacy physical mapping")
            self.workspace_error = ''
            self.history_revision += 1
            self.session._notify()
            return True
        except (sqlite3.Error, OSError, ValueError) as exc:
            return self._workspace_failure(exc)

    def assign_slot(self, slot, *, replace=False):
        if not self._can_change_chat() or not self.chat_id:
            return False
        try:
            previous = self.history.slots().get(slot)
            if previous and previous != self.chat_id and not replace:
                return self._workspace_failure("This slot already has a chat. Confirm reassignment first.")
            self.history.assign(slot, self.chat_id)
            self.selected_slot = slot
            self.history.set_preference('selected_slot', slot)
            self.history_revision += 1
            self.workspace_error = ''
            self.changed.emit()
            return True
        except (sqlite3.Error, ValueError) as exc:
            return self._workspace_failure(exc)

    def select_slot(self, slot):
        if not self._can_change_chat():
            return False
        if slot not in (1, 2, 3, 4):
            return False
        identity = self.history.slots()[slot]
        self.selected_slot = slot
        self.history.set_preference('selected_slot', slot)
        if identity:
            return self.select_chat(identity)
        self.changed.emit()
        return self._workspace_failure("This slot is empty. Choose a saved chat, then Assign to slot.")

    def save_draft(self, text):
        if not self.chat_id or self.history_error:
            return
        try:
            chat = self.current_chat
            if text != chat['draft']:
                self.history.update_chat(self.chat_id, draft=text)
                self.history_revision += 1
        except sqlite3.Error as exc:
            self.history_error = f"Could not save history: {exc}. New turns are disabled."
            self._workspace_failure(self.history_error)

    def submit_chat(self, prompt, sandbox="read-only"):
        if not self.chat_id or self.history_error:
            return self._workspace_failure(self.history_error or "Create or select a chat first.")
        if self.busy or self.debug._session_locked:
            return self._workspace_failure("The current task is busy or Windows is locked.")
        chat = self.current_chat
        if chat['archived'] or chat['readonly_reason']:
            return self._workspace_failure(chat['readonly_reason'] or "Restore this chat before sending.")
        if self.chat_id not in self.history.slots().values():
            return self._workspace_failure("Assign this chat to one of the four slots before sending.")
        if self.mode != chat['backend'] or self.session.project != chat['directory']:
            return self._workspace_failure("Reopen this chat to restore its backend and project before sending.")
        if not prompt.strip() or sandbox not in ('read-only', 'workspace-write'):
            return False
        if not Path(chat['directory']).is_dir():
            return self._workspace_failure("The project folder is unavailable. History remains readable.")
        try:
            if self.session.phase in TERMINAL:
                self.session.acknowledge()
            self.save_draft(prompt)
            if self.history_error:
                return False
            if self.mode == 'real':
                self.real_backend.restore_thread(chat['thread_id'])
            turn = self.history.begin_turn(self.chat_id, prompt)
            self._active_turn = (self.chat_id, turn, self.session.run_id + 1)
            started = (self.real_backend.start(prompt, sandbox) if self.mode == 'real'
                       else self.backend.start(prompt, self.debug.scenario_picker.currentData()))
            if not started:
                self.history.snapshot(turn, '', 'failed', 'Request was not started.')
                self._active_turn = None
                return False
            if not self.real_backend.resume_error:
                self.history.update_chat(self.chat_id, draft='')
            self.workspace_error = ''
            self.flush_history()
            if self.mode == 'simulator':
                self.debug._schedule_auto()
            return True
        except (sqlite3.Error, OSError, ValueError) as exc:
            return self._workspace_failure(exc)

    def _session_changed(self):
        if (not self.closed and self._active_turn and self._active_turn[2] == self.session.run_id
                and self.session.phase != Phase.IDLE):
            self._history_dirty = True
            durable_thread_changed = (self.mode == 'real' and self.real_backend.thread_id and
                self._saved_thread_id != self.real_backend.thread_id)
            if durable_thread_changed or self.session.phase not in (Phase.WORKING, Phase.APPROVAL):
                self.flush_history()
        self.changed.emit()

    def flush_history(self):
        if not self._history_dirty or not self._active_turn or self.history_error:
            return
        chat, turn, run = self._active_turn
        if run != self.session.run_id:
            return
        try:
            state = {Phase.WORKING: 'working', Phase.APPROVAL: 'approval',
                     Phase.COMPLETED: 'completed', Phase.FAILED: 'failed',
                     Phase.CANCELLED: 'cancelled', Phase.IDLE: 'completed'}[self.session.phase]
            # During explicit shutdown preserve the fact that work did not finish.
            outcome = self.session.outcome
            if self.closed and state in ('working', 'approval'):
                state = 'interrupted'
                outcome = 'App closed before completion; approvals are stale.'
            self.history.snapshot(turn, self.session.output, state, outcome,
                                  thread_id=self.real_backend.thread_id if self.mode == 'real' else None)
            if self.real_backend.resume_error:
                self.history.update_chat(chat, readonly_reason=self.real_backend.resume_error)
            self._saved_thread_id = self.real_backend.thread_id if self.mode == 'real' else None
            self._history_dirty = False
            self.history_revision += 1
        except sqlite3.Error as exc:
            self.history_error = f"Could not save history: {exc}. New turns are disabled."
            self.workspace_error = self.history_error

    def update_current_chat(self, **fields):
        if not self._can_change_chat() or not self.chat_id:
            return False
        try:
            self.history.update_chat(self.chat_id, **fields)
            self.history_revision += 1
            self.changed.emit()
            return True
        except (sqlite3.Error, ValueError) as exc:
            return self._workspace_failure(exc)

    def delete_current_chat(self):
        if not self._can_change_chat() or not self.chat_id:
            return False
        self.flush_history()
        try:
            self.history.delete_chat(self.chat_id)
        except sqlite3.Error as exc:
            return self._workspace_failure(exc)
        self.real_backend.close()
        self.real_backend.restore_thread(None)
        self.chat_id = None
        self._active_turn = None
        self.history_revision += 1
        self.session.prompt = self.session.output = self.session.outcome = ''
        self.session.phase = Phase.IDLE
        self.debug.prompt_edit.clear()
        self.debug.setWindowTitle('Keybow Codex • Debug')
        self.session._notify()
        return True
