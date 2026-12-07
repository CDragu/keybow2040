"""Deterministic gesture/race tests with no Qt or real backend."""
import unittest
from desktop.key_router import SlotTarget, WorkspaceKeyRouter, MUSIC_KEYS, MUSIC_HOLD_LIMIT


class Clock:
    def __init__(self):
        self.now = 10.0
    def __call__(self):
        return self.now
    def advance(self, seconds=.04):
        self.now += seconds


class Adapter:
    def __init__(self):
        self.live = True
        self.empty = True
        self.current = object()
        self.slots = {1:'a',2:'b',3:'c',4:'d'}
        self.actions = []
        self.invalidations = 0
    def context_valid(self): return self.live
    def queue_empty(self): return self.empty
    def slot_target(self, slot): return SlotTarget(slot,self.slots[slot])
    def slot_valid(self, target): return self.slots[target.slot] == target.conversation_id
    def runtime_target(self): return self.current
    def stop_target(self): return self.current
    def review_target(self, choice, arm): return (self.current,choice,arm) if arm == 'fresh' else None
    def invalidate_review(self): self.invalidations += 1
    def dispatch(self, action, target, guard):
        if guard(): self.actions.append((action,target))


class FixedRouterTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.adapter = Adapter()
        self.router = WorkspaceKeyRouter(self.adapter,self.clock)
    def edge(self, key, down=True, arm=None, age=0):
        self.router.edge(key,down,arm,self.clock()-age)
    def commit(self):
        self.clock.advance(.12)
        self.router.tick()
    def tap(self, key):
        self.edge(key)
        self.clock.advance(.03)
        self.edge(key,False)
    def test_fixed_slot_mapping_single_double_and_long(self):
        for key,slot in ((9,1),(10,2),(11,3),(6,4)):
            self.clock.advance(.4)
            self.tap(key)
            self.assertEqual(self.adapter.actions[-1],('select',SlotTarget(slot,self.adapter.slots[slot])))
        self.tap(6)
        self.assertEqual(self.adapter.actions[-1][0],'open')
        self.edge(9)
        self.clock.advance(.75)
        self.router.tick()
        self.assertEqual(self.adapter.actions[-1],('assign',SlotTarget(1,'a')))
        count = len(self.adapter.actions)
        self.router.tick()
        self.edge(9,False)
        self.assertEqual(len(self.adapter.actions),count)
    def test_assignment_changes_cannot_retarget_a_held_gesture(self):
        self.edge(9)
        self.adapter.slots[1] = 'replacement'
        self.edge(9,False)
        self.assertEqual(self.adapter.actions,[])
    def test_simultaneous_slot_chord_is_inert(self):
        self.edge(9)
        self.edge(10)
        self.clock.advance(.8)
        self.router.tick()
        self.edge(9,False)
        self.edge(10,False)
        self.assertEqual(self.adapter.actions,[])
    def test_reserved_keys_do_not_send_create_or_approve(self):
        self.tap(4)
        self.tap(5)
        self.commit()
        self.assertEqual(self.adapter.actions,[])
    def test_review_only_once_and_decline_and_ambiguous_chord_rejected(self):
        self.edge(7,arm='fresh')
        self.edge(8,arm='fresh')
        self.commit()
        self.assertEqual(self.adapter.actions,[])
        self.edge(7,False)
        self.edge(8,False)
        self.edge(8,arm='fresh')
        self.commit()
        self.assertEqual(self.adapter.actions[-1][1][1],'decline')
    def test_duplicate_and_stale_edges_do_not_repeat_actions(self):
        self.edge(0,age=2)
        self.commit()
        self.assertEqual(self.adapter.actions,[])
        self.edge(0,False)
        self.edge(0)
        self.edge(0)
        self.commit()
        self.commit()
        self.assertEqual([a for a,_ in self.adapter.actions],['ask'])
    def test_stop_and_speak_capture_original_target(self):
        original = self.adapter.current
        self.edge(3)
        self.adapter.current = object()
        self.commit()
        self.assertEqual(self.adapter.actions[-1],('stop',original))
        self.edge(1)
        spoken = self.adapter.current
        self.commit()
        self.adapter.current = object()
        self.edge(1,False)
        self.assertEqual(self.adapter.actions[-1],('speak_stop',spoken))
    def test_music_suppresses_pending_ai_and_held_actions_do_not_replay(self):
        self.edge(7,arm='fresh')
        self.edge(2)
        self.edge(3)
        self.edge(0)
        self.edge(1)
        self.commit()
        self.assertEqual(self.adapter.actions,[])
        self.edge(2,False)
        self.edge(3)
        self.edge(7,arm='fresh')
        self.commit()
        self.assertEqual(self.adapter.actions,[])
        self.edge(3,False)
        self.edge(3)
        self.commit()
        self.assertEqual(self.adapter.actions[-1][0],'stop')
    def test_disconnect_reset_cancels_speech_gestures_and_held_modifier_does_not_arm(self):
        self.edge(1)
        self.router.reset([1,2,7])
        self.assertEqual(self.adapter.actions[-1][0],'speak_cancel')
        count = len(self.adapter.actions)
        self.clock.advance(.04)
        self.edge(3)
        self.commit()
        self.assertEqual(len(self.adapter.actions),count)
        self.assertFalse(self.router.music)
        self.assertTrue(self.router.suppressed)

    def test_short_speak_tap_never_starts_microphone_and_stale_release_cancels(self):
        self.tap(1)
        self.commit()
        self.assertEqual(self.adapter.actions,[])
        self.edge(1)
        self.commit()
        self.assertEqual(self.adapter.actions[-1][0],'speak_start')
        self.edge(1,False,age=2)
        self.assertEqual(self.adapter.actions[-1][0],'speak_cancel')
    def test_backlog_lock_and_epoch_change_cancel_delayed_decisions(self):
        self.edge(7,arm='fresh')
        self.adapter.empty = False
        self.commit()
        self.assertEqual(self.adapter.actions,[])
        self.adapter.empty = True
        self.edge(7,False)
        self.edge(7,arm='fresh')
        self.router.reset([7])
        self.commit()
        self.assertEqual(self.adapter.actions,[])
        self.adapter.live = False
        self.edge(3)
        self.commit()
        self.assertEqual(self.adapter.actions,[])

    def test_press_in_same_clock_tick_as_reset_requires_release_and_fresh_press(self):
        self.router.reset()
        self.edge(0)
        self.commit()
        self.assertEqual(self.adapter.actions,[])
        self.edge(0,False)
        self.clock.advance()
        self.edge(0)
        self.commit()
        self.assertEqual([a for a,_ in self.adapter.actions],['ask'])

    def test_music_routes_all_seven_controls_once_without_ai_actions(self):
        self.edge(2)
        for key, command in MUSIC_KEYS.items():
            self.clock.advance(.04)
            self.edge(key)
            self.edge(key)  # duplicate held down cannot repeat a toggle
            self.commit()
            self.assertEqual(self.adapter.actions[-1], ('media', command))
            self.edge(key, False)
        self.assertEqual(len(self.adapter.actions), 7)
        for key in (1, 3, 7, 8):
            self.tap(key)
        self.commit()
        self.assertEqual(len(self.adapter.actions), 7)

    def test_music_release_cancels_queued_media_and_held_keys_need_release(self):
        self.edge(2)
        self.clock.advance()
        self.edge(10)
        self.edge(2, False)
        self.commit()
        self.assertEqual(self.adapter.actions, [])
        self.clock.advance()
        self.edge(2)
        self.edge(10)
        self.commit()
        self.assertEqual(self.adapter.actions, [])
        self.edge(10, False)
        self.clock.advance()
        self.edge(10)
        self.commit()
        self.assertEqual(self.adapter.actions, [('media', 6)])

    def test_press_held_before_music_never_becomes_media(self):
        self.edge(9)
        self.clock.advance()
        self.edge(2)
        self.edge(9, False)
        self.commit()
        self.assertEqual(self.adapter.actions, [])
        self.clock.advance()
        self.tap(9)
        self.commit()
        self.assertEqual(self.adapter.actions, [('media', 5)])

    def test_music_stale_edges_and_backlog_do_not_send_commands(self):
        self.edge(2, age=2)
        self.clock.advance()
        self.tap(10)
        self.commit()
        self.assertFalse(self.router.music)
        self.assertEqual(self.adapter.actions, [])
        self.edge(2, False)
        self.clock.advance()
        self.edge(2)
        self.clock.advance()
        self.edge(10, age=2)
        self.commit()
        self.edge(10, False)
        self.tap(9)
        self.adapter.empty = False
        self.commit()
        self.adapter.empty = True
        self.commit()
        self.assertEqual(self.adapter.actions, [])

    def test_lost_music_release_times_out_and_never_enables_ai_while_held(self):
        self.edge(2)
        self.clock.advance(MUSIC_HOLD_LIMIT)
        self.router.tick()
        self.assertFalse(self.router.music)
        self.assertTrue(self.router.suppressed)
        self.tap(3)
        self.tap(10)
        self.commit()
        self.assertEqual(self.adapter.actions, [])
        self.edge(2, False)
        self.clock.advance()
        self.tap(3)
        self.commit()
        self.assertEqual(self.adapter.actions, [('stop', self.adapter.current)])

    def test_music_reset_and_lost_context_require_a_fresh_modifier(self):
        for reset in ('epoch', 'lock'):
            with self.subTest(reset=reset):
                self.setUp()
                self.edge(2)
                self.clock.advance()
                self.edge(10)
                if reset == 'epoch':
                    self.router.reset([2, 10])
                else:
                    self.adapter.live = False
                    self.router.tick()
                    self.adapter.live = True
                self.commit()
                self.assertFalse(self.router.music)
                self.assertEqual(self.adapter.actions, [])
