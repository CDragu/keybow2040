"""Fixed Workspace key gestures. No Qt, network I/O, or arbitrary RPC dispatch."""
from dataclasses import dataclass
import time

SLOT_KEYS = {9: 1, 10: 2, 11: 3, 6: 4}
REVIEW_KEYS = {7: 'once', 8: 'decline'}
# Workspace physical key -> existing Spotify controller command index.
MUSIC_KEYS = {9: 5, 10: 6, 11: 7, 6: 8, 4: 9, 5: 10, 0: 11}
MUSIC_HOLD_LIMIT = 30.0
LONG_PRESS = 0.7
DOUBLE_PRESS = 0.32
ACTION_DELAY = 0.09
MAX_EVENT_AGE = 0.75


@dataclass(frozen=True)
class SlotTarget:
    slot: int
    conversation_id: str | None


class WorkspaceKeyRouter:
    """Adapter supplies finite actions and immutable review/turn bindings.

    A fresh held Music key exclusively routes bounded Spotify commands.
    Snapshot-held keys never count as fresh presses. All delayed actions carry
    the router epoch, captured target and receipt time, never UI selection.
    """
    def __init__(self, adapter, clock=time.monotonic):
        self.adapter, self.clock = adapter, clock
        self.epoch = 0
        self.held = set()
        self.blocked = set()
        self.downs = {}
        self.pending = []
        self.last_tap = None
        self.music = False
        self.music_since = float('inf')
        self.executing = False
        self.speech = None
        self.speech_started = False
        self.since = float('-inf')

    @property
    def suppressed(self):
        return self.music or 2 in self.held

    def reset(self, held=(), *, preserve_tap=False):
        if self.speech is not None:
            self.adapter.dispatch('speak_cancel', self.speech, lambda: True)
        tap = self.last_tap if preserve_tap else None
        self.epoch += 1
        self.held = set(held)
        self.blocked = set(held)
        self.downs.clear()
        self.pending.clear()
        self.speech = None
        self.speech_started = False
        self.music = False
        self.music_since = float('inf')
        self.last_tap = tap
        self.since = self.clock()
        self.adapter.invalidate_review()

    def _invoke(self, action, target, guard):
        self.executing = True
        try:
            return self.adapter.dispatch(action, target, guard)
        finally:
            self.executing = False

    def edge(self, index, pressed, arm=None, received=None):
        now = self.clock()
        when = now if received is None else received
        if type(index) is not int or not 0 <= index < 12 or type(pressed) is not bool:
            return
        if (index in self.held) == pressed:
            return
        fresh = 0 <= now - when <= MAX_EVENT_AGE and when > self.since
        if pressed:
            self.held.add(index)
        else:
            self.held.discard(index)
            self.blocked.discard(index)
        if index == 1 and not pressed and self.speech is not None:
            target, started = self.speech, self.speech_started
            self.speech, self.speech_started = None, False
            self.pending = [p for p in self.pending if p[0] != 'speak_start']
            if started:
                action = 'speak_stop' if fresh and self.adapter.context_valid() and not self.suppressed else 'speak_cancel'
                self._invoke(action, target, lambda: True)
            return
        if not self.adapter.context_valid():
            self.pending.clear()
            self.downs.clear()
            return
        if index == 2:
            if pressed and fresh and index not in self.blocked:
                self.music = True
                self.music_since = when
                self.blocked.update(self.held - {2})
                self.pending.clear()
                self.downs.clear()
                self.last_tap = None
                if self.speech is not None:
                    self._invoke('speak_cancel', self.speech, lambda: True)
                    self.speech = None
                    self.speech_started = False
                self.adapter.invalidate_review()
            elif not pressed:
                self.music = False
                self.blocked.update(self.held)
                self.pending.clear()
                self.downs.clear()
                self.adapter.invalidate_review()
            return
        if self.music:
            if (pressed and fresh and index not in self.blocked and index in MUSIC_KEYS
                    and when > self.music_since):
                self.pending.append(('media', MUSIC_KEYS[index], self.epoch, now))
            return
        if self.suppressed or index in self.blocked or not fresh:
            self.downs.pop(index, None)
            return
        if index in SLOT_KEYS:
            if pressed:
                self.adapter.invalidate_review()
                if self.downs or len(self.held & SLOT_KEYS.keys()) > 1:
                    self.downs.clear()
                    self.last_tap = None
                    self.blocked.update(self.held & SLOT_KEYS.keys())
                    return
                self.pending.clear()
                self.downs[index] = (self.adapter.slot_target(SLOT_KEYS[index]), now, False)
            else:
                down = self.downs.pop(index, None)
                if not down or down[2] or not self.adapter.slot_valid(down[0]):
                    return
                target = down[0]
                if now - down[1] >= LONG_PRESS:
                    self._invoke('assign', target, self.adapter.context_valid)
                    self.last_tap = None
                else:
                    double = self.last_tap and self.last_tap[0] == target and now - self.last_tap[1] <= DOUBLE_PRESS
                    self._invoke('open' if double else 'select', target, self.adapter.context_valid)
                    self.last_tap = None if double else (target, now)
            return
        if pressed and index in (0,1,3):
            self.adapter.invalidate_review()
            self.pending = [p for p in self.pending if p[0] != 'review']
        if index == 1:
            if pressed:
                self.speech = self.adapter.runtime_target()
                self.speech_started = False
                self.pending.append(('speak_start', self.speech, self.epoch, now))
            return
        if not pressed:
            return
        if index in REVIEW_KEYS:
            if self.held & REVIEW_KEYS.keys() != {index} or any(p[0] == 'review' for p in self.pending):
                self.pending.clear()
                self.blocked.update(self.held & REVIEW_KEYS.keys())
                self.adapter.invalidate_review()
                return
            target = self.adapter.review_target(REVIEW_KEYS[index], arm)
            if target is not None:
                self.pending.append(('review', target, self.epoch, now))
        elif index == 3:
            target = self.adapter.stop_target()
            if target:
                self.pending.append(('stop', target, self.epoch, now))
        elif index == 0:
            self.pending.append(('ask', self.adapter.runtime_target(), self.epoch, now))
        # 4 and 5 are primary spares. No Send, New Chat, or session approval key.

    def tick(self):
        now = self.clock()
        if not self.adapter.context_valid():
            self.pending.clear()
            self.downs.clear()
            self.last_tap = None
            self.blocked.update(self.held)
            if self.music:
                self.music = False
                self.adapter.invalidate_review()
            if self.speech is not None:
                self.adapter.dispatch('speak_cancel', self.speech, lambda: True)
                self.speech = None
                self.speech_started = False
            return
        if self.music and now - self.music_since >= MUSIC_HOLD_LIMIT:
            # A missing release must not leave a persistent media layer.
            # Snapshot-held Music still suppresses AI until physically released.
            self.reset(self.held)
            return
        if self.suppressed and not self.music:
            self.pending.clear()
            return
        for index, (target, started, done) in tuple(self.downs.items()):
            if not done and LONG_PRESS <= now - started <= 2.0:
                self.downs[index] = (target, started, True)
                if self.adapter.slot_valid(target):
                    self._invoke('assign', target, self.adapter.context_valid)
                self.last_tap = None
        pending, self.pending = self.pending, []
        for action, target, epoch, started in pending:
            if now - started < ACTION_DELAY:
                self.pending.append((action, target, epoch, started))
                continue
            def guard(epoch=epoch, started=started, media=action == 'media'):
                return (epoch == self.epoch and 0 <= self.clock() - started <= MAX_EVENT_AGE
                        and (self.music if media else not self.suppressed) and self.adapter.context_valid()
                        and self.adapter.queue_empty())
            if guard():
                if action == 'speak_start':
                    if self.speech is target and 1 in self.held:
                        self.speech_started = self._invoke(action,target,guard) is not False
                else:
                    self._invoke(action, target, guard)
