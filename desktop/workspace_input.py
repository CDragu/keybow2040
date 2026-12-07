"""Finite physical-key adapter for Workspace; Debug retains its legacy router."""
from desktop.key_router import SlotTarget, WorkspaceKeyRouter
from desktop.workspace_review import WorkspaceReview
from desktop.spotify import SPOTIFY_KEYS


class WorkspaceInput:
    def __init__(self, controller):
        self.controller = controller
        self.capabilities = frozenset()
        self.signature = None
        self.media_status = 'Hold Music for Spotify controls.'
        self.review = WorkspaceReview(controller)
        self.router = WorkspaceKeyRouter(self)

    def reset(self, held=(), *, hide_review=False, preserve_tap=False):
        self.signature = None
        self.router.reset(held, preserve_tap=preserve_tap)
        self.review.invalidate(hide=hide_review)

    def observe_context(self):
        c = self.controller
        signature = (c.session.identity, c.session.run_id, c.real_backend.generation)
        if self.signature is not None and signature != self.signature:
            self.router.reset(c.debug._physical_held)
            self.review.invalidate(hide=True)
        self.signature = signature

    def context_valid(self):
        c = self.controller
        return (not c.closed and not c._routing_suspended and c.interface == 'workspace'
                and not c.debug._session_locked and c.debug._live_pi())

    def queue_empty(self):
        return self.controller.keybow_server.events.empty()

    def invalidate_review(self):
        self.review.invalidate()
        if hasattr(self.controller,'dictation') and self.router.suppressed:
            self.controller.dictation.cancel('Music activated; recording discarded.')

    def slot_target(self, slot):
        return SlotTarget(slot, self.controller.history.slots()[slot])

    def slot_valid(self, target):
        return self.controller.history.slots().get(target.slot) == target.conversation_id

    def runtime_target(self):
        c = self.controller
        return c.current_runtime if c.chat_id and c.history.slots().get(c.selected_slot) == c.chat_id else None

    def stop_target(self):
        c = self.controller
        if self.runtime_target() is None:
            return None
        return c.capture_turn_target()

    def review_target(self, choice, arm):
        return self.review.hardware_target(choice, arm)

    def dispatch(self, action, target, guard):
        c = self.controller
        if action == 'speak_stop':
            return c.dictation.stop_pi(target)
        if action == 'speak_cancel':
            c.dictation.cancel_pi(target)
            return True
        if not guard():
            return False
        if action == 'media':
            if target not in SPOTIFY_KEYS or not self.router.music:
                return False
            changed = c.spotify.submit(target)
            self.media_status = ('Sending: ' + SPOTIFY_KEYS[target][1] + '…' if changed
                                 else 'Spotify unavailable or busy. Release and try again.')
            c.debug.spotify_status.setText(self.media_status)
            return changed
        if action in ('select','open','assign'):
            if not self.slot_valid(target):
                return False
            if action == 'assign':
                c.show_workspace()
                c.selected_slot = target.slot
                c.workspace.slot_picker.setCurrentIndex(target.slot - 1)
                c.workspace.chat_list.setFocus()
                if c.runtime_busy(target.conversation_id):
                    return c._workspace_failure('This slot is busy. Stop or resolve it before reassignment.')
                return c._workspace_failure('Choose a saved chat, then use Assign. Reassignment requires confirmation.')
            selected = c.select_slot(target.slot)
            if action == 'open' or target.conversation_id is None:
                self.review.invalidate(hide=True)
                c.show_workspace()
                c.workspace.slot_picker.setCurrentIndex(target.slot - 1)
                (c.workspace.response if target.conversation_id else c.workspace.chat_list).setFocus()
            return selected
        if action == 'ask':
            if target is None or target is not c.current_runtime or self.runtime_target() is not target:
                c.show_workspace()
                return c._workspace_failure('Assign a conversation to a slot before using Ask.')
            if self.review.dialog and self.review.dialog.isVisible():
                return c._workspace_failure('Finish or close the visible review before opening the composer.')
            return c.show_quick_command()
        if action == 'stop':
            return c.cancel_target(target, source='Pi', input_guard=guard)
        if action == 'review':
            def armed():
                return (guard() and target.epoch == c.debug._physical_epoch
                        and self.review.hardware_arm() == target.arm)
            return self.review.decide(target.target, target.choice, source='Pi', input_guard=armed)
        if action == 'speak_start':
            return c.dictation.start(target,source='Pi') is not None
        return False

    def tick(self):
        self.observe_context()
        self.review.refresh()
        self.router.tick()

    def sync_link(self):
        c = self.controller
        if not c.keybow_server.running:
            return
        token = self.review.hardware_arm()
        phase = c.debug._phase_name()
        if phase == 'approval' and token is None:
            phase = 'working'  # do not light legacy approval keys on an old Pi bridge
        extra = {}
        if 'workspace_leds_v2' in self.capabilities:
            extra['workspace'] = self.led_state(token)
        c.keybow_server.publish(phase, arm=token, approval_keys=[7,8] if token else None,
                               cue=c.debug._cue, cue_id=c.debug._cue_id, **extra)

    def led_state(self, token=None):
        c = self.controller
        return {'slots': [c.slot_led_status(identity) for identity in c.history.slots().values()],
                'selected': c.selected_slot, 'music': self.router.music,
                'review': bool(token) and not self.router.suppressed}
