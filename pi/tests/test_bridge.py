"""Simulated original 12-key Pi hardware, no GPIO/network dependencies."""
import queue
import unittest

from pi.bridge import PiBridge
from pi.service import MockHardware


class Clock:
    def __init__(self):
        self.value = 10.0

    def __call__(self):
        return self.value

    def advance(self, delta=0.01):
        self.value += delta


class FakeClient:
    def __init__(self):
        self.events = queue.Queue()
        self.epoch = 1
        self.connected = True
        self.sent = []
        self.held = None
        self.closed = False

    def set_held(self, held):
        self.held = set(held)

    def send_key(self, index, pressed, arm, epoch):
        self.sent.append((index, pressed, arm, epoch))
        return True

    def close(self):
        self.closed = True


class BridgeTests(unittest.TestCase):
    def test_workspace_display_is_optional_and_cleared_on_debug_or_disconnect(self):
        from keybow_net.effects import workspace_frame
        state = {'slots':['working','approval','completed','failed'],
                 'selected':2, 'music':False, 'review':False}
        self.client.events.put(('state',1,{'phase':'working','arm':None,
                                         'workspace':state,'cue':None,'cue_id':0}))
        self.bridge.tick()
        self.assertEqual(tuple(self.hw.leds),workspace_frame(state,self.clock()))
        self.client.events.put(('state',1,{'phase':'idle','arm':None,'cue':None,'cue_id':0}))
        self.bridge.tick()
        self.assertIsNone(self.bridge.effects.workspace)
        self.client.events.put(('state',1,{'phase':'working','arm':None,
                                         'workspace':state,'cue':None,'cue_id':0}))
        self.bridge.tick()
        self.client.events.put(('disconnected',1))
        self.bridge.tick()
        self.assertIsNone(self.bridge.effects.workspace)
        self.assertEqual(self.bridge.effects.phase,'offline')

    def test_workspace_display_malformed_payloads_fail_closed(self):
        from pi.bridge import PiClient
        from keybow_net.protocol import ProtocolError
        for workspace in (None, {'slots':['idle']*1000},
                          {'slots':['idle']*4,'selected':1,'music':True,'review':True}):
            with self.subTest(workspace=workspace), self.assertRaises(ProtocolError):
                PiClient._validate_state({'phase':'idle','arm':None,'workspace':workspace})
    def setUp(self):
        self.clock = Clock()
        self.hw = MockHardware()
        self.client = FakeClient()
        self.bridge = PiBridge(self.hw, self.client, clock=self.clock)
        self.client.events.put(("connected", 1))
        self.bridge.tick()

    def arm(self, token="abc", cue_id=1):
        self.client.events.put(("state", 1, {
            "phase": "approval", "arm": token, "cue": None, "cue_id": cue_id}))
        self.bridge.tick()

    def test_multikey_press_release_preserves_each_edge(self):
        self.arm()
        self.clock.advance()
        self.hw.emit(0, True)
        self.hw.emit(1, True)
        self.hw.emit(5, True)
        self.bridge.tick()
        self.assertEqual(self.bridge.held, {0, 1, 5})
        self.assertEqual(self.client.sent[:3], [
            (0, True, "abc", 1), (1, True, "abc", 1), (5, True, None, 1)])
        self.clock.advance()
        self.hw.emit(1, False)
        self.hw.emit(0, False)
        self.bridge.tick()
        self.assertEqual(self.bridge.held, {5})
        self.assertEqual(self.client.sent[-2:], [
            (1, False, None, 1), (0, False, None, 1)])
        self.assertEqual(self.client.held, {5})
        self.assertEqual(len(self.hw.leds), 12)
        self.assertGreaterEqual(len(self.hw.frames), 1)

    def test_old_press_does_not_gain_new_arm_token(self):
        self.clock.advance()
        self.hw.emit(0, True)
        self.clock.advance()
        self.arm()
        self.bridge.tick()
        self.assertEqual(self.client.sent[-1], (0, True, None, 1))
        self.assertNotIn(0, self.bridge.armed_ready)
        self.clock.advance()
        self.hw.emit(0, False)
        self.bridge.tick()
        self.assertIn(0, self.bridge.armed_ready)
        self.clock.advance()
        self.hw.emit(0, True)
        self.bridge.tick()
        self.assertEqual(self.client.sent[-1], (0, True, "abc", 1))

    def test_pressed_before_state_delivery_not_armed(self):
        self.clock.advance()
        self.hw.emit(2, True)
        self.clock.advance()
        self.arm("new")
        self.assertEqual(self.client.sent[-1], (2, True, None, 1))

    def test_rearm_requires_new_press_and_disconnect_fails_closed(self):
        self.arm("one")
        self.clock.advance()
        self.hw.emit(0, True)
        self.bridge.tick()
        self.arm("two", 2)
        self.assertEqual(self.bridge.arm, "two")
        self.clock.advance()
        self.hw.emit(0, False)
        self.bridge.tick()
        self.clock.advance()
        self.hw.emit(0, True)
        self.bridge.tick()
        self.assertEqual(self.client.sent[-1][2], "two")
        self.client.events.put(("disconnected", 1))
        self.bridge.tick()
        self.assertEqual(self.bridge.effects.phase, "offline")
        self.assertIsNone(self.bridge.arm)
        count = len(self.client.sent)
        self.clock.advance()
        self.hw.emit(0, False)
        self.bridge.tick()
        self.clock.advance()
        self.hw.emit(0, True)
        self.bridge.tick()
        self.assertEqual(len(self.client.sent), count)

    def test_workspace_mapping_tags_only_fresh_7_8_and_keeps_legacy_default(self):
        self.clock.advance()
        self.hw.emit(7,True)  # held before the review: cannot acquire its token
        self.bridge.tick()
        self.client.events.put(('state',1,{'phase':'approval','arm':'v2',
            'approval_keys':[7,8],'cue':None,'cue_id':2}))
        self.bridge.tick()
        self.clock.advance()
        self.hw.emit(7,True)
        self.hw.emit(8,True)
        self.hw.emit(0,True)
        self.bridge.tick()
        self.assertIn((8,True,'v2',1),self.client.sent)
        self.assertIn((0,True,None,1),self.client.sent)
        self.clock.advance()
        self.hw.emit(7,False)
        self.bridge.tick()
        self.clock.advance()
        self.hw.emit(7,True)
        self.bridge.tick()
        self.assertEqual(self.client.sent[-1],(7,True,'v2',1))
        self.assertEqual(self.bridge.effects.approval_keys,(7,8))
        self.arm('legacy',3)
        self.assertEqual(self.bridge.approval_keys,(0,1,2))
        self.clock.advance()
        self.hw.emit(0,False)
        self.bridge.tick()
        self.clock.advance()
        self.hw.emit(0,True)
        self.bridge.tick()
        self.assertEqual(self.client.sent[-1],(0,True,'legacy',1))

    def test_same_token_mapping_change_rejects_queued_edges_and_malformed_map(self):
        from pi.bridge import PiClient
        from keybow_net.protocol import ProtocolError
        self.arm('same')
        self.clock.advance()
        self.hw.emit(7,True)
        self.clock.advance()
        self.client.events.put(('state',1,{'phase':'approval','arm':'same',
            'approval_keys':[7,8],'cue':None,'cue_id':2}))
        self.bridge.tick()
        self.assertEqual(self.client.sent[-1],(7,True,None,1))
        with self.assertRaises(ProtocolError):
            PiClient._validate_state({'phase':'approval','arm':'same','approval_keys':[4,5],
                                      'cue':None,'cue_id':2})

    def test_led_and_event_cues(self):
        self.client.events.put(("state", 1, {
            "phase": "completed", "arm": None,
            "cue": "accepted", "cue_id": 5}))
        self.bridge.tick()
        self.assertEqual(self.bridge.effects.phase, "completed")
        self.assertEqual(self.bridge.effects.cue, "accepted")
        self.assertEqual(self.bridge.last_cue_id, 5)

    def tearDown(self):
        self.bridge.close()
        self.assertTrue(self.hw.closed)
        self.assertTrue(self.client.closed)


if __name__ == "__main__":
    unittest.main()
