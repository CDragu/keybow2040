"""W3 four-slot session manager; GUI selection never routes backend events."""
from pathlib import Path
import sqlite3
import time

from desktop.core import Phase, TERMINAL
from desktop.sessions import SessionRuntime, TurnTarget, workspace_scope


class WorkspaceSessions:
    @property
    def current_runtime(self):
        return self.runtimes[self.chat_id] if self.chat_id else self.default_runtime

    @property
    def session(self):
        return self.current_runtime.session

    @property
    def backend(self):
        return self.current_runtime.simulator

    @property
    def real_backend(self):
        return self.current_runtime.real

    @property
    def mode(self):
        return self.current_runtime.mode

    @mode.setter
    def mode(self, value):
        self.current_runtime.mode = value

    @property
    def _active_turn(self):
        return self.current_runtime.active_turn

    @property
    def busy(self):
        """Selected chat only. Use any_busy for shared lifecycle decisions."""
        return self.current_runtime.busy

    def all_runtimes(self):
        return (self.default_runtime, *tuple(self.runtimes.values()))

    @property
    def active_count(self):
        return sum(runtime.busy for runtime in self.all_runtimes())

    @property
    def any_busy(self):
        return any(runtime.busy for runtime in self.all_runtimes())

    @property
    def pending_count(self):
        return sum(runtime.session.phase == Phase.APPROVAL for runtime in self.all_runtimes())

    def runtime_busy(self, identity):
        runtime = self.runtimes.get(identity)
        return bool(runtime and runtime.busy)

    def chat_status(self, identity):
        runtime = self.runtimes.get(identity)
        return runtime.session.phase.value if runtime else 'Saved'

    def slot_led_status(self, identity):
        if not identity:
            return 'empty'
        runtime = self.runtimes.get(identity)
        phase = runtime.session.phase if runtime else Phase.IDLE
        if phase in (Phase.WORKING, Phase.APPROVAL):
            return 'working' if phase == Phase.WORKING else 'approval'
        result = self.history.latest_result(identity)
        if result and self.history.preference('ack_result_' + identity) == result['id']:
            return 'idle'
        state = result['state'] if result else ''
        if phase == Phase.COMPLETED or state == 'completed':
            return 'completed'
        if phase == Phase.FAILED or state in ('failed', 'interrupted'):
            return 'failed'
        return 'idle'

    def acknowledge_result(self):
        if self.closed or self.busy or not self.chat_id:
            return False
        try:
            result = self.history.latest_result(self.chat_id)
            if result:
                self.history.set_preference('ack_result_' + self.chat_id, result['id'])
            self.session.acknowledge()
            self.history_revision += 1
            self.changed.emit()
            return True
        except sqlite3.Error as exc:
            return self._workspace_failure(exc)

    @property
    def current_chat(self):
        return self.history.chat(self.chat_id) if self.chat_id else None

    def _workspace_failure(self, message):
        self.workspace_error = str(message)
        if self.debug:
            self.debug.statusBar().showMessage(self.workspace_error)
        self.changed.emit()
        return False

    def _can_select_chat(self):
        if self.closed:
            return False
        if self.debug and self.debug._virtual_held:
            return self._workspace_failure('Release held virtual keys before changing chats.')
        if self.default_runtime.busy:
            return self._workspace_failure('Finish or stop the unsaved Debug session before choosing saved chats.')
        return True

    def _can_change_chat(self):
        if not self._can_select_chat():
            return False
        if self.history_error:
            return self._workspace_failure(self.history_error)
        if self.busy:
            return self._workspace_failure('Finish or stop this chat before reassigning, archiving or deleting it.')
        return True

    def _fence_selection(self):
        """Disarm the old review; queued/held legacy keys cannot target a new chat."""
        previous = self.interface
        self.dictation.cancel('Chat selection changed; recording discarded.')
        self._routing_suspended = True
        self.interface = 'workspace'
        self.debug._forget_presentation()
        self.debug._poll_link()
        self.interface = previous
        self._routing_suspended = False
        self.workspace_input.reset(self.debug._physical_held, hide_review=True,
                                   preserve_tap=self.workspace_input.router.executing)
        if not self.keybow_server.events.empty():
            return self._workspace_failure('Pi events are still arriving. Try selecting again.')
        self._blocked_keys = set(self.debug._physical_held)
        self._mapping_since = time.monotonic()
        self.debug._shown_key = None
        self.debug._pressed_approvals.clear()
        return True

    def create_chat(self, directory, title, backend='real'):
        if not self._can_select_chat():
            return False
        if self.history_error:
            return self._workspace_failure(self.history_error)
        try:
            project = self.history.project(directory)
            identity = self.history.create_chat(project['id'], title, backend)
            self.history_revision += 1
            self.select_chat(identity)
            return identity
        except (sqlite3.Error, OSError, ValueError) as exc:
            return self._workspace_failure(exc)

    def select_chat(self, identity):
        if not self._can_select_chat():
            return False
        if self.history_error and identity not in self.runtimes:
            return self._workspace_failure(self.history_error)
        try:
            chat = self.history.chat(identity)
            if not self._fence_selection():
                return False
            self.flush_history()
            previous_runtime = self.current_runtime
            if not previous_runtime.busy:
                previous_runtime.real.close()
            if identity not in self.runtimes:
                command = ([self.settings.codex_path, 'app-server'] if self.settings.codex_path
                           else previous_runtime.real.command)
                runtime = SessionRuntime(identity, chat['directory'], chat['backend'],
                    audit=self.audit, command=command, process_factory=previous_runtime.real.process_factory)
                runtime.real.set_session_locked(self.debug._session_locked)
                runtime.real.restore_thread(chat['thread_id'] if chat['backend'] == 'real' else None)
                runtime.saved_thread_id = chat['thread_id']
                runtime.session.subscribe(lambda r=runtime: self._runtime_changed(r))
                self.runtimes[identity] = runtime
                turns = self.history.turns(identity)
                if turns and chat['backend'] == 'real' and not chat['thread_id'] and not chat['readonly_reason']:
                    self.history.update_chat(identity, readonly_reason=
                        'No durable Codex thread was saved. History is read-only; create a new chat.')
                if turns:
                    runtime.session.prompt = turns[-1]['prompt']
                    runtime.session.output = turns[-1]['output']
                    runtime.session.outcome = turns[-1]['outcome']
            self.chat_id = identity
            self.session.presented = None
            for slot, assigned in self.history.slots().items():
                if assigned == identity:
                    self.selected_slot = slot
                    if not self.history_error:
                        self.history.set_preference('selected_slot', slot)
            if self.workspace:
                self.workspace.reset_sandbox()
            if not self.history_error:
                self.history.set_preference('selected_chat', identity)
            self.debug.mode_picker.blockSignals(True)
            self.debug.mode_picker.setCurrentIndex(self.debug.mode_picker.findData(self.mode))
            self.debug.mode_picker.blockSignals(False)
            self.debug.sandbox_picker.setCurrentIndex(0)
            self.debug.prompt_edit.blockSignals(True)
            self.debug.prompt_edit.setPlainText(chat['draft'])
            self.debug.prompt_edit.blockSignals(False)
            self.debug.history.clear()
            self.debug._last_history_count = 0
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
            if self.runtime_busy(previous):
                return self._workspace_failure('This slot is running or awaiting approval. Stop or resolve it before reassignment.')
            if previous and previous != self.chat_id and not replace:
                return self._workspace_failure('This slot already has a chat. Confirm reassignment first.')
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
        if not self._can_select_chat() or slot not in (1,2,3,4):
            return False
        identity = self.history.slots()[slot]
        self.selected_slot = slot
        if not self.history_error:
            self.history.set_preference('selected_slot', slot)
        if identity:
            return self.select_chat(identity)
        self.changed.emit()
        return self._workspace_failure('This slot is empty. Choose a saved chat, then Assign to slot.')

    def save_draft(self, text):
        return self.save_chat_draft(self.chat_id, text)

    def save_chat_draft(self, identity, text):
        if not identity or self.history_error or self.closed:
            return False
        try:
            if text != self.history.chat(identity)['draft']:
                self.history.update_chat(identity, draft=text)
                self.history_revision += 1
            return True
        except (sqlite3.Error, ValueError) as exc:
            self.history_error = f'Could not save history: {exc}. New turns are disabled.'
            self._workspace_failure(self.history_error)
            return False

    def attachment_signature(self):
        return tuple((row['id'],row['digest']) for row in self.history.attachment_rows(self.chat_id)) if self.chat_id else ()

    def submit_chat(self, prompt, sandbox='read-only', attachment_signature=None):
        if self.dictation.active:
            return self._workspace_failure('Release Speak and finish or cancel dictation before sending.')
        if not self.chat_id or self.history_error:
            return self._workspace_failure(self.history_error or 'Create or select a chat first.')
        if self.busy or self.debug._session_locked:
            return self._workspace_failure('This chat is busy or Windows is locked.')
        if self.active_count >= 4:
            return self._workspace_failure('Four turns are already active. Finish or stop one before starting another.')
        if self.default_runtime.busy:
            return self._workspace_failure('Stop the unsaved Debug turn before starting saved chats.')
        chat = self.current_chat
        if chat['archived'] or chat['readonly_reason']:
            return self._workspace_failure(chat['readonly_reason'] or 'Restore this chat before sending.')
        if self.chat_id not in self.history.slots().values():
            return self._workspace_failure('Assign this chat to one of the four slots before sending.')
        if self.mode != chat['backend'] or self.session.project != chat['directory']:
            return self._workspace_failure('Reopen this chat to restore its backend and project before sending.')
        if not prompt.strip() or sandbox not in ('read-only', 'workspace-write'):
            return False
        runtime = self.current_runtime  # immutable target for all subsequent work
        self.workspace_input.observe_context()
        try:
            signature = self.attachment_signature()
            if signature and attachment_signature is None:
                return self._workspace_failure('Review attachments in Workspace or Quick Command before sending.')
            if attachment_signature is not None and signature != attachment_signature:
                return self._workspace_failure('Attachments changed. Review them and press Send again.')
            from desktop.attachments import validate_batch
            snapshots = validate_batch([self.history.attachment(self.chat_id,key) for key,_ in signature])
            wire_inputs = [item.wire() for item in snapshots]
            scope = workspace_scope(chat['directory'])
            for other in self.all_runtimes():
                if other is runtime or not other.busy:
                    continue
                if (scope.overlaps(other.scope) if other.scope else True) and (
                        sandbox == 'workspace-write' or other.sandbox == 'workspace-write'):
                    return self._workspace_failure('Project conflict: another active turn uses this working tree. Use a separate repository or an existing isolated Git worktree.')
                if (chat['backend'] == 'real' and chat['thread_id'] and
                        chat['thread_id'] in (other.real.thread_id, other.real.resume_target)):
                    return self._workspace_failure('That Codex thread is already active in another chat.')
            if self.session.phase in TERMINAL:
                self.session.acknowledge()
            self.save_draft(prompt)
            if self.history_error:
                return False
            if self.mode == 'real':
                self.real_backend.restore_thread(chat['thread_id'])
            turn = self.history.begin_turn(self.chat_id, prompt, [key for key,_ in signature])
            runtime.active_turn = (self.chat_id, turn, self.session.run_id + 1)
            runtime.scope, runtime.sandbox = scope, sandbox
            started = (runtime.real.start(prompt, sandbox, attachment_inputs=wire_inputs) if runtime.mode == 'real'
                       else runtime.simulator.start(prompt, self.debug.scenario_picker.currentData()))
            if not started:
                self.history.snapshot(turn, '', 'failed', 'Request was not started.')
                runtime.active_turn = None
                return False
            if not runtime.real.resume_error:
                self.history.update_chat(self.chat_id, draft='')
                self.history.clear_draft_attachments(self.chat_id,[key for key,_ in signature])
            self.workspace_error = ''
            self.workspace_input.observe_context()
            self.flush_history()
            if runtime.mode == 'simulator':
                self.debug._schedule_auto()
            return True
        except (sqlite3.Error, OSError, ValueError) as exc:
            return self._workspace_failure(exc)

    def capture_turn_target(self):
        runtime = self.current_runtime
        if not runtime.busy:
            return None
        return TurnTarget(runtime, runtime.session.run_id, runtime.real.generation, runtime.real.turn_id)

    def cancel_target(self, target, source='desktop', input_guard=None):
        if target is None or self.closed:
            return False
        runtime = target.runtime
        def current():
            return (runtime in self.all_runtimes() and runtime.busy
                    and runtime.session.run_id == target.run_id
                    and runtime.real.generation == target.generation
                    and (target.turn_id is None or runtime.real.turn_id == target.turn_id)
                    and (input_guard is None or input_guard()))
        if not current():
            return False
        changed = (runtime.real.cancel(source=source, guard=current) if runtime.mode == 'real'
                   else runtime.session.cancel())
        if changed and runtime is self.current_runtime:
            self.debug._cue_event('cancelled')
        return changed

    def _runtime_changed(self, runtime):
        if not self.closed and runtime.active_turn and runtime.active_turn[2] == runtime.session.run_id and runtime.session.phase != Phase.IDLE:
            runtime.dirty = True
            thread_changed = runtime.mode == 'real' and runtime.real.thread_id and runtime.saved_thread_id != runtime.real.thread_id
            if thread_changed or runtime.session.phase not in (Phase.WORKING, Phase.APPROVAL):
                self._flush_runtime(runtime)
        if self.debug and runtime is self.current_runtime:
            self.debug.render()
        if self.debug and self.managed and not self.closed:
            phase = runtime.session.phase
            request = runtime.session.request
            key = (runtime.session.run_id, phase, request.request_id if request else None)
            previous = self._notifications.get(runtime.session.identity)
            self._notifications[runtime.session.identity] = key
            foreground = any(w and w.isVisible() and w.isActiveWindow() for w in (self.debug, self.workspace))
            if key != previous and (runtime is not self.current_runtime or not foreground):
                text = {Phase.APPROVAL: 'Needs review. Open Workspace and select its slot.',
                        Phase.COMPLETED: 'Task completed.', Phase.FAILED: 'Task failed.'}.get(phase)
                if text:
                    slot = next((n for n, identity in self.history.slots().items() if identity == runtime.chat_id), None)
                    self.notify(f'Keybow · Slot {slot:02d}' if slot else 'Keybow · Debug', text)
        self.changed.emit()

    def _flush_runtime(self, runtime):
        if not runtime.dirty or not runtime.active_turn or self.history_error:
            return
        chat, turn, run = runtime.active_turn
        if run != runtime.session.run_id:
            return
        try:
            phase = runtime.session.phase
            if phase == Phase.IDLE:
                return  # acknowledging a result must not rewrite its terminal state
            state = {Phase.WORKING:'working', Phase.APPROVAL:'approval', Phase.COMPLETED:'completed',
                     Phase.FAILED:'failed', Phase.CANCELLED:'cancelled'}[phase]
            outcome = runtime.session.outcome
            if self.closed and runtime.busy:
                state, outcome = 'interrupted', 'App closed before completion; approvals are stale.'
            self.history.snapshot(turn, runtime.session.output, state, outcome,
                                  thread_id=runtime.real.thread_id if runtime.mode == 'real' else None)
            self.history.save_details(turn,runtime.session.activities,runtime.session.diff)
            if runtime.real.resume_error:
                self.history.update_chat(chat, readonly_reason=runtime.real.resume_error)
            runtime.saved_thread_id = runtime.real.thread_id if runtime.mode == 'real' else None
            runtime.dirty = False
            self.history_revision += 1
        except sqlite3.Error as exc:
            self.history_error = f'Could not save history: {exc}. New turns are disabled.'
            self.workspace_error = self.history_error

    def flush_history(self):
        for runtime in self.all_runtimes():
            self._flush_runtime(runtime)

    def poll_backends(self):
        for runtime in self.all_runtimes():
            runtime.real.poll()
            # Completed saved runtimes retain their state but no idle subprocess.
            # This keeps the process bound at four, even with many saved chats.
            if runtime.chat_id and not runtime.busy and runtime.real.transport:
                self._flush_runtime(runtime)
                runtime.real.close()

    def configure_codex(self, command):
        for runtime in self.all_runtimes():
            if not runtime.busy:
                runtime.real.close()
                runtime.real.command = command

    def set_session_locked(self, locked):
        if locked and hasattr(self,'dictation'):
            self.dictation.cancel('Windows locked; recording discarded.')
            if self.dictation.settings:
                self.dictation.settings.hide()
        if locked and hasattr(self, 'quick'):
            self.quick.hide(restore=False, save=False)
            if self.quick.settings_dialog:
                self.quick.settings_dialog.hide()
        if hasattr(self, 'workspace_input'):
            self.workspace_input.reset(self.debug._physical_held, hide_review=locked)
        for runtime in self.all_runtimes():
            runtime.session.presented = None
            runtime.real.set_session_locked(locked)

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
        runtime = self.runtimes.pop(self.chat_id)
        runtime.real.close()
        self.chat_id = None
        self.history_revision += 1
        self.debug.prompt_edit.clear()
        self.debug.setWindowTitle('Keybow Codex • Debug')
        self.session._notify()
        return True
