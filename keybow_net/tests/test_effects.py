import unittest

from keybow_net.effects import (LightEngine, KEYS, validate_workspace, workspace_frame,
                                WORKSPACE_SLOT_KEYS, WORKSPACE_MUSIC_KEYS)


class EffectsTests(unittest.TestCase):
    def test_four_independent_statuses_selection_and_animation(self):
        state = {'slots': ['working', 'approval', 'completed', 'failed'],
                 'selected': 1, 'music': False, 'review': False}
        a, b = workspace_frame(state, 0), workspace_frame(state, .5)
        self.assertNotEqual(a[9], b[9])
        self.assertNotEqual(a[10], b[10])
        self.assertGreater(a[9][2], a[9][0])
        self.assertGreater(a[10][0], a[10][1])
        self.assertGreater(a[11][1], a[11][0])
        self.assertGreater(a[6][0], a[6][1])
        self.assertEqual(a[7:9], ((0,0,0), (0,0,0)))
        changed = workspace_frame({**state, 'selected': 3}, 0)
        self.assertGreater(changed[11][1], a[11][1])
        self.assertEqual(changed[10], a[10])

    def test_music_overlay_restores_latest_states_without_cue_or_ripple_pollution(self):
        e = LightEngine()
        state = {'slots': ['empty', 'idle', 'working', 'approval'],
                 'selected': 2, 'music': True, 'review': False}
        e.workspace = state
        e.key(7, True, 0)
        e.trigger('failed', 0)
        frame = e.frame(.1)
        self.assertEqual({i for i, pixel in enumerate(frame) if pixel != (0,0,0)}, WORKSPACE_MUSIC_KEYS)
        self.assertTrue(all(pixel[1] > pixel[0] for pixel in frame if pixel != (0,0,0)))
        state['slots'][2] = 'completed'  # changes while the overlay is active
        state['music'] = False
        restored = e.frame(.1)
        self.assertEqual(restored, workspace_frame(state, .1))
        self.assertEqual(restored[9], (0,0,0))
        self.assertGreater(restored[11][1], restored[11][0])
        e.workspace = None
        self.assertNotEqual(e.frame(.1), restored)

    def test_workspace_schema_is_bounded_and_copies_mutable_slots(self):
        good = {'slots': ['empty']*4, 'selected': 1, 'music': False, 'review': False}
        copied = validate_workspace(good)
        good['slots'][0] = 'idle'
        self.assertEqual(copied['slots'][0], 'empty')
        for bad in (None, [], {}, {**good, 'slots': ['idle']*5}, {**good, 'selected': True},
                    {**good, 'music': 1}, {**good, 'review': 'yes'},
                    {**good, 'slots': ['queued']*4}, {**good, 'prompt': 'never send'},
                    {**good, 'music': True, 'review': True}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_workspace(bad)

    def test_all_workspace_status_frames_are_bounded_and_review_requires_authority(self):
        for status in ('empty', 'idle', 'working', 'approval', 'completed', 'failed'):
            for now in (0, .2, .5, 100):
                state = {'slots': [status]*4, 'selected': 4, 'music': False, 'review': True}
                frame = workspace_frame(state, now)
                self.assertEqual(len(frame), 12)
                self.assertTrue(all(0 <= v <= 255 for pixel in frame for v in pixel))
                self.assertGreater(frame[7][1], 50)
                self.assertGreater(frame[8][0], 50)
    def test_workspace_review_keys_do_not_light_legacy_approval_keys(self):
        engine = LightEngine(0)
        engine.approval_keys = (7,8)
        engine.set_phase('approval',0)
        frame = engine.frame(.2)
        self.assertGreater(frame[7][0],100)
        self.assertGreater(frame[8][0],100)
        self.assertEqual(frame[0],(23,9,17))
        self.assertEqual(frame[1],(23,9,17))
        self.assertEqual(frame[2],(23,9,17))

    def test_all_phases_have_bounded_rgb_frames(self):
        e = LightEngine()
        for phase in ("idle", "working", "approval", "completed",
                      "failed", "cancelled", "offline"):
            e.set_phase(phase, 1)
            for at in (1, 1.35, 3):
                frame = e.frame(at)
                self.assertEqual(len(frame), KEYS)
                self.assertTrue(all(len(pixel) == 3 and
                                    all(0 <= v <= 255 for v in pixel)
                                    for pixel in frame))

    def test_simultaneous_holds_and_independent_releases(self):
        e = LightEngine()
        e.set_phase("approval", 1)
        self.assertTrue(e.key(0, True, 1.1))
        self.assertTrue(e.key(5, True, 1.11))
        self.assertFalse(e.key(5, True, 1.12))
        self.assertEqual(e.held, {0, 5})
        lit = e.frame(1.2)
        self.assertGreater(lit[0][2], lit[1][2])
        self.assertGreater(lit[5][2], lit[6][2])
        self.assertTrue(e.key(0, False, 1.3))
        self.assertEqual(e.held, {5})
        self.assertEqual(len(e.frame(1.4)), 12)
        self.assertTrue(e.key(5, False, 1.5))
        self.assertFalse(e.held)

    def test_cue_and_success_animation_evolve(self):
        e = LightEngine()
        e.set_phase("working", 0)
        e.trigger("accepted", 0.5)
        self.assertNotEqual(e.frame(.6), e.frame(2))
        e.set_phase("completed", 3)
        self.assertNotEqual(e.frame(3.15), e.frame(5))

    def test_reject_bad_keys_and_unknown_effect(self):
        e = LightEngine()
        self.assertFalse(e.key(12, True, 0))
        self.assertFalse(e.key(-1, True, 0))
        self.assertFalse(e.trigger("unsupported", 0))
        with self.assertRaises(ValueError):
            e.set_phase("unknown", 0)


if __name__ == "__main__":
    unittest.main()
