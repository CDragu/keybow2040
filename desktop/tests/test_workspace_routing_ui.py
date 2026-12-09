"""W4 fixed physical mappings, foreground review proofs and multi-chat races."""
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget
from PySide6.QtTest import QTest
from desktop.app import MainWindow
from desktop.core import Phase
from desktop.tests.test_codex_backend import FakeTransport
from desktop.tests.test_physical_ui import FakeLink
from desktop.tests.test_spotify_ui import FakeSpotify


class WorkspaceRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])
    def setUp(self):
        self.window = MainWindow(spotify=FakeSpotify())
        self.c = self.window.controller
        self.window.auto_play.setChecked(False)
        self.c.real_backend.process_factory = FakeTransport
        self.c.show_workspace()
        self.ids = []
        for n in range(1,5):
            self.ids.append(self.c.create_chat(Path.cwd(),f'Chat {n}','real'))
            self.c.assign_slot(n)
        self.c.select_slot(1)
        self.link = FakeLink()
        self.window.keybow_server = self.link
        self.link.events.put(('connected',1))
        self.link.events.put(('snapshot',1,[],frozenset({'approval_keys_v2'})))
        self.window._poll_link()
        QTest.qWait(40)
    def tearDown(self):
        self.c.shutdown()
        if self.c.workspace_input.review.dialog:
            self.c.workspace_input.review.dialog.close()
        self.c.workspace.close()
        self.window.close()
        self.app.processEvents()
    def edge(self, key, down=True, arm=None, *, epoch=None, age=0):
        # A fresh human press follows a routing fence by a distinct clock tick.
        # Windows monotonic clocks may repeat the timestamp of the last release
        # (which can select a slot and reset routing). Equality must stay inert.
        if down:
            QTest.qWait(35)
        self.link.events.put(('key',epoch or self.link.connection_epoch,key,down,arm,time.monotonic()-age))
        self.window._poll_link()
    def tap(self, key):
        self.edge(key)
        QTest.qWait(35)
        self.edge(key,False)
    def commit(self): QTest.qWait(140)
    def start(self, slot):
        self.c.select_slot(slot)
        self.c.submit_chat(f'Task {slot}')
        runtime = self.c.current_runtime
        wire = runtime.real.transport
        for msg in ({'id':1,'result':{}}, {'id':2,'result':{'thread':{'id':f'thread-{slot}'}}},
                    {'id':3,'result':{'turn':{'id':f'turn-{slot}'}}}):
            wire.feed(msg)
            runtime.real.poll()
        self.window._poll_link()
        QTest.qWait(35)
        return runtime,wire
    def request(self, slot):
        runtime,wire = self.start(slot)
        wire.feed({'method':'item/started','params':{'threadId':f'thread-{slot}','turnId':f'turn-{slot}',
            'item':{'id':'item','type':'commandExecution','command':'echo safe','cwd':runtime.session.project}}})
        wire.feed({'id':55,'method':'item/commandExecution/requestApproval','params':{
            'threadId':f'thread-{slot}','turnId':f'turn-{slot}','itemId':'item','reason':'Review',
            'availableDecisions':['accept','acceptForSession','decline']}})
        runtime.real.poll()
        return runtime,wire
    def open_review(self):
        authority = self.c.workspace_input.review
        self.assertTrue(authority.open())
        d = authority.dialog
        # Native foreground is controlled explicitly in offscreen fixtures only.
        for obj,name in ((d.windows,'is_foreground'),(d,'isActiveWindow')):
            p = patch.object(obj,name,return_value=True)
            p.start()
            self.addCleanup(p.stop)
        d.update()
        QTest.qWait(70)
        self.window._poll_link()
        self.assertTrue(authority.valid(authority.target(),'once'))
        return authority,d

    def test_no_review_no_hardware_then_rendered_review_accepts_once(self):
        runtime,wire = self.request(1)
        self.edge(7,arm='invented')
        self.commit()
        self.assertEqual(wire.responses,[])
        self.edge(7,False)
        authority,d = self.open_review()
        arm = authority.hardware_arm()
        self.assertTrue(arm)
        self.assertEqual(self.link.approval_keys,[7,8])
        self.edge(7,arm=arm)
        self.commit()
        self.assertEqual(wire.responses,[(55,{'decision':'accept'})],
                         f'router={vars(self.c.workspace_input.router)} arm={authority.hardware_arm()} presented={authority.presented}')
        self.edge(7,arm=arm)
        self.commit()
        self.assertEqual(len(wire.responses),1)
        self.assertEqual(runtime.session.phase,Phase.WORKING)

    def test_legacy_bridge_never_arms_fixed_keys_but_desktop_review_works(self):
        self.c.workspace_input.capabilities = frozenset()
        runtime,wire = self.request(1)
        authority,d = self.open_review()
        self.assertIsNone(authority.hardware_arm())
        self.assertIsNone(self.link.approval_keys)
        self.edge(7,arm='old-token')
        self.commit()
        self.assertEqual(wire.responses,[])
        d.buttons['once'].click()
        self.assertEqual(wire.responses,[(55,{'decision':'accept'})])

    def test_held_cross_chat_press_cannot_approve_another_request(self):
        one,wire1 = self.request(1)
        authority,d = self.open_review()
        old_arm = authority.hardware_arm()
        self.edge(7,arm=old_arm)
        two,wire2 = self.request(2)  # fences old pending decision, keeps key held
        authority,d = self.open_review()
        self.assertIsNone(authority.hardware_arm())
        self.edge(7,arm=old_arm)
        self.commit()
        self.assertEqual(wire1.responses,[])
        self.assertEqual(wire2.responses,[])
        self.edge(7,False)
        QTest.qWait(35)
        fresh = authority.hardware_arm()
        self.assertTrue(fresh)
        self.assertNotEqual(old_arm,fresh)
        self.edge(7,arm=old_arm)
        self.commit()
        self.assertEqual(wire2.responses,[])
        self.edge(7,False)
        self.edge(7,arm=fresh)
        self.commit()
        self.assertEqual(wire1.responses,[])
        self.assertEqual(wire2.responses,[(55,{'decision':'accept'})])

    def test_approve_decline_chord_and_music_hold_never_approve(self):
        runtime,wire = self.request(1)
        authority,d = self.open_review()
        arm = authority.hardware_arm()
        self.edge(7,arm=arm)
        self.edge(8,arm=arm)
        self.commit()
        self.assertEqual(wire.responses,[])
        self.edge(7,False)
        self.edge(8,False)
        QTest.qWait(40)
        arm = authority.hardware_arm()
        self.edge(7,arm=arm)
        self.edge(2)
        for key in (0,1,3,8): self.edge(key,arm=arm)
        self.commit()
        self.assertEqual(wire.responses,[])
        self.assertEqual(runtime.session.phase,Phase.APPROVAL)
        self.assertIsNone(authority.hardware_arm())
        self.edge(2,False)
        self.commit()
        self.assertEqual(wire.responses,[])
        for key in (0,1,3,7,8): self.edge(key,False)
        # Offscreen Windows may defer repaint of a disabled dialog. Exercise an
        # actual new paint after the modifier has gone and all keys are released;
        # release alone must never manufacture a rendered review proof.
        d.repaint()
        QTest.qWait(70)
        arm = authority.hardware_arm()
        self.assertTrue(arm, f'presented={authority.presented} visible={authority.visible()} router={vars(self.c.workspace_input.router)}')
        self.edge(8,arm=arm)
        self.commit()
        self.assertEqual(wire.responses,[(55,{'decision':'decline'})])

    def test_slot_select_does_not_focus_double_opens_and_long_opens_assignment(self):
        self.c.workspace.hide()
        self.tap(10)
        self.assertEqual(self.c.chat_id,self.ids[1])
        self.assertFalse(self.c.workspace.isVisible())
        self.tap(10)
        self.assertTrue(self.c.workspace.isVisible())
        QTest.qWait(40)
        self.edge(6)
        QTest.qWait(780)
        self.assertEqual(self.c.workspace.slot_picker.currentData(),4)
        self.assertTrue(self.c.workspace.projects_window.isVisible())
        self.assertEqual(self.c.selected_slot,2)
        self.edge(6,False)
        self.assertEqual(list(self.c.history.slots().values()),self.ids)
        self.assertEqual(len(self.c.history.chats()),4)

    def test_background_key_selects_slot_three_for_next_ask(self):
        workspace = self.c.workspace
        self.c.select_slot(3)
        workspace.prompt.setPlainText('Draft for slot three')
        self.c.select_slot(1)
        workspace.hide()
        other_app = QWidget()
        self.addCleanup(other_app.close)
        other_app.show()
        other_app.activateWindow()
        self.app.processEvents()

        self.tap(11)
        self.commit()
        self.assertEqual(self.c.selected_slot, 3)
        self.assertEqual(self.c.chat_id, self.ids[2])
        self.assertTrue(workspace.slot_buttons[3].isChecked())
        self.assertFalse(workspace.isVisible())

        self.tap(0)
        self.commit()
        quick = self.c.quick
        self.assertTrue(quick.dialog.isVisible())
        self.assertEqual(quick.dialog.heading.text(), 'Slot 03 · Chat 3')
        self.assertEqual(quick.target.chat_id, self.ids[2])
        self.assertEqual(quick.dialog.prompt.toPlainText(), 'Draft for slot three')

    def test_projects_window_browsing_keeps_selected_chat_draft_and_background_run(self):
        running, wire = self.start(2)
        self.c.select_slot(3)
        workspace = self.c.workspace
        workspace.prompt.setPlainText('Keep this Workspace draft')
        turn = running.active_turn
        sent = list(wire.sent)

        workspace.chats_button.click()
        self.assertTrue(workspace.projects_window.isVisible())
        self.assertEqual(workspace.project_picker.currentData(), self.c.current_chat['project_id'])
        self.assertEqual(workspace.project.text(), Path.cwd().name)
        self.assertEqual(workspace.project_path.text(), self.c.current_chat['directory'])
        workspace.search.setText('Chat 1')
        self.assertEqual(workspace.chat_list.count(), 1)
        workspace.chat_list.setCurrentRow(0)
        self.assertEqual(workspace.manager_chat_id(), self.ids[0])
        self.assertEqual(self.c.chat_id, self.ids[2])
        QTest.keyClick(workspace.projects_window, Qt.Key_Escape)

        self.assertFalse(workspace.projects_window.isVisible())
        self.assertEqual(self.c.selected_slot, 3)
        self.assertEqual(self.c.chat_id, self.ids[2])
        self.assertTrue(workspace.slot_buttons[3].isChecked())
        self.assertEqual(workspace.prompt.toPlainText(), 'Keep this Workspace draft')
        self.assertEqual(self.c.current_chat['draft'], 'Keep this Workspace draft')
        self.assertEqual(running.session.phase, Phase.WORKING)
        self.assertIs(running.active_turn, turn)
        self.assertEqual(wire.sent, sent)
        self.assertIn('Working', workspace.slot_buttons[2].text())

    def test_manager_confirms_slot_replacement_and_keeps_displaced_chat(self):
        workspace = self.c.workspace
        project_id = self.c.current_chat['project_id']
        saved = self.c.history.create_chat(project_id, 'Saved chat', 'real')
        workspace.chats_button.click()
        workspace.search.setText('Saved chat')
        workspace.chat_list.setCurrentRow(0)
        workspace.slot_picker.setCurrentIndex(2)

        with patch.object(QMessageBox, 'question', return_value=QMessageBox.No):
            workspace.assign_button.click()
        self.assertEqual(self.c.history.slots()[3], self.ids[2])
        self.assertEqual(self.c.chat_id, self.ids[0])

        with patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes) as question:
            workspace.assign_button.click()
        self.assertIn('Chat 3', question.call_args.args[2])
        self.assertEqual(self.c.history.slots()[3], saved)
        self.assertEqual(self.c.history.chat(self.ids[2])['title'], 'Chat 3')
        self.assertEqual(self.c.chat_id, saved)
        self.assertFalse(workspace.projects_window.isVisible())

    def test_ask_opens_idle_captured_draft_spares_inert_and_stop_is_isolated(self):
        one,wire1 = self.start(1)
        two,wire2 = self.start(2)
        self.c.select_slot(3)
        self.c.save_draft('Keep this draft')
        self.c.workspace.hide()
        self.tap(0)
        self.commit()
        self.assertTrue(self.c.quick.dialog.isVisible())
        self.assertEqual(self.c.quick.dialog.prompt.toPlainText(),'Keep this draft')
        for key in (4,5): self.tap(key)
        self.commit()
        self.assertEqual(one.session.phase,Phase.WORKING)
        self.assertEqual(two.session.phase,Phase.WORKING)
        self.c.quick.hide(restore=False)
        self.c.select_slot(2)
        self.tap(3)
        self.commit()
        self.assertEqual(two.session.phase,Phase.CANCELLED)
        self.assertEqual(one.session.phase,Phase.WORKING)
        self.assertEqual(wire2.sent[-1][1],'turn/interrupt')
        self.assertFalse(any(m == 'turn/interrupt' for _,m,_ in wire1.sent))

    def test_disconnect_snapshot_lock_and_wrong_generation_cannot_approve(self):
        runtime,wire = self.request(1)
        authority,d = self.open_review()
        arm = authority.hardware_arm()
        self.edge(7,arm=arm)
        self.link.connected = False
        self.link.events.put(('disconnected',1))
        self.window._poll_link()
        self.commit()
        self.assertEqual(wire.responses,[])
        self.link.connected = True
        self.link.connection_epoch = 2
        self.link.events.put(('connected',2))
        self.link.events.put(('snapshot',2,[7],frozenset({'approval_keys_v2'})))
        self.window._poll_link()
        self.edge(7,arm=arm,epoch=1)
        self.commit()
        self.assertEqual(wire.responses,[])
        self.window._set_session_locked(True)
        self.assertEqual(wire.responses,[(55,{'decision':'decline'})])
        self.assertIsNone(authority.hardware_arm())

    def test_four_pending_reviews_only_selected_window_decides_and_lock_declines_rest(self):
        pending = [self.request(slot) for slot in range(1,5)]
        authority,d = self.open_review()
        self.assertEqual(self.c.pending_count,4)
        self.assertIn('Chat 4',d.heading.text())
        d.buttons['session'].click()  # explicit UI only; hardware has no session key
        self.assertEqual(pending[3][1].responses,[(55,{'decision':'acceptForSession'})])
        self.assertTrue(all(not wire.responses for _,wire in pending[:3]))
        self.window._set_session_locked(True)
        for runtime,wire in pending[:3]:
            self.assertEqual(wire.responses,[(55,{'decision':'decline'})])
        self.assertEqual(len(pending[3][1].responses),1)
        self.assertEqual(self.c.pending_count,0)

    def test_enter_is_not_default_approval_and_escape_only_closes_review(self):
        runtime,wire = self.request(1)
        authority,d = self.open_review()
        d.buttons['once'].setFocus()
        QTest.keyClick(d.buttons['once'],Qt.Key_Return)
        self.assertEqual(wire.responses,[])
        QTest.keyClick(d,Qt.Key_Escape)
        self.assertFalse(d.isVisible())
        self.assertEqual(runtime.session.phase,Phase.APPROVAL)
        self.assertEqual(wire.responses,[])
        self.assertIsNone(authority.hardware_arm())

    def test_empty_slot_opens_picker_and_never_uses_the_previous_chat_for_stop(self):
        one,wire = self.start(1)
        self.c.history.assign(2,None)  # an explicitly unassigned physical slot
        before = len(self.c.history.chats())
        self.tap(10)
        self.assertEqual(self.c.selected_slot,2)
        self.assertEqual(self.c.workspace.slot_picker.currentData(),2)
        self.assertTrue(self.c.workspace.projects_window.isVisible())
        self.assertEqual(len(self.c.history.chats()),before)
        self.tap(3)
        self.commit()
        self.assertEqual(one.session.phase,Phase.WORKING)
        self.assertFalse(any(m == 'turn/interrupt' for _,m,_ in wire.sent))

    def test_desktop_review_remains_available_without_pi_and_stale_click_is_rejected(self):
        runtime,wire = self.request(1)
        authority,d = self.open_review()
        d.buttons['once'].pressed.emit()
        self.link.connected = False
        self.link.events.put(('disconnected',1))
        self.window._poll_link()
        self.assertTrue(d.isVisible())
        d.buttons['once'].clicked.emit()
        self.assertEqual(wire.responses,[])
        d.update()
        QTest.qWait(80)
        self.assertTrue(authority.valid(authority.target(),'once'))
        d.buttons['once'].click()
        self.assertEqual(wire.responses,[(55,{'decision':'accept'})])

    def test_native_foreground_loss_and_queued_server_resolution_win(self):
        runtime,wire = self.request(1)
        authority,d = self.open_review()
        arm = authority.hardware_arm()
        self.edge(7,arm=arm)
        with patch.object(d.windows,'is_foreground',return_value=False):
            self.commit()
            self.assertEqual(wire.responses,[])
            self.assertIsNone(authority.hardware_arm())
        self.edge(7,False)
        d.update()
        QTest.qWait(80)
        arm = authority.hardware_arm()
        self.edge(7,arm=arm)
        wire.feed({'method':'serverRequest/resolved','params':{'threadId':'thread-1','requestId':55}})
        self.commit()
        self.assertEqual(wire.responses,[])

    def test_music_all_seven_controls_are_spotify_only_while_workspace_hidden(self):
        one, wire1 = self.start(1)
        two, wire2 = self.start(2)
        self.c.workspace.hide()
        selected = self.c.chat_id
        self.edge(2)
        self.assertTrue(self.c.workspace_input.router.music)
        for key in (9, 10, 11, 6, 4, 5, 0):
            self.edge(key)
            self.commit()
            self.edge(key)  # duplicate down stays inert
            self.edge(key, False)
        self.assertEqual(self.c.spotify.keys, [5, 6, 7, 8, 9, 10, 11])
        for key in (1, 3, 7, 8):
            self.tap(key)
        self.commit()
        self.assertEqual(self.c.chat_id, selected)
        self.assertFalse(self.c.workspace.isVisible())
        self.assertEqual(one.session.phase, Phase.WORKING)
        self.assertEqual(two.session.phase, Phase.WORKING)
        self.assertFalse(any(m == 'turn/interrupt' for wire in (wire1,wire2) for _,m,_ in wire.sent))
        self.edge(2, False)
        self.assertFalse(self.c.workspace_input.router.music)

    def test_independent_leds_restore_latest_completion_and_acknowledgement_is_durable(self):
        one, _ = self.start(1)
        two, _ = self.request(2)
        three, wire3 = self.start(3)
        four, wire4 = self.start(4)
        wire4.feed({'method':'turn/completed','params':{'threadId':'thread-4',
                    'turn':{'id':'turn-4','status':'failed','error':{'message':'Failed'}}}})
        four.real.poll()
        self.c.select_slot(1)
        self.c.workspace_input.capabilities |= {'workspace_leds_v2'}
        self.window._poll_link()
        self.assertEqual(self.link.workspace['slots'], ['working','approval','working','failed'])
        self.assertFalse(self.link.workspace['review'])
        self.edge(2)
        self.assertTrue(self.link.workspace['music'])
        wire3.feed({'method':'turn/completed','params':{'threadId':'thread-3',
                    'turn':{'id':'turn-3','status':'completed'}}})
        three.real.poll()
        self.window._poll_link()
        self.assertTrue(self.link.workspace['music'])
        self.assertEqual(self.link.workspace['slots'][2], 'completed')
        self.edge(2, False)
        self.assertFalse(self.link.workspace['music'])
        self.assertEqual(self.link.workspace['slots'], ['working','approval','completed','failed'])
        self.c.select_slot(3)
        self.c.workspace.ack_result_button.click()
        self.window._poll_link()
        self.assertEqual(self.link.workspace['slots'][2], 'idle')
        result = self.c.history.latest_result(self.ids[2])
        self.assertEqual(result['state'], 'completed')
        # A fresh runtime reads the durable acknowledgement, not transient phase.
        self.c.runtimes.pop(self.ids[2]).real.close()
        self.c.chat_id = self.ids[0]
        self.c.select_chat(self.ids[2])
        self.assertEqual(self.c.slot_led_status(self.ids[2]), 'idle')

    def test_music_lock_reconnect_snapshot_and_old_epoch_never_replay(self):
        self.edge(2)
        self.edge(10)
        self.window._set_session_locked(True)
        self.commit()
        self.assertEqual(self.c.spotify.keys, [])
        self.window._set_session_locked(False)
        self.link.connection_epoch = 2
        self.link.events.put(('connected',2))
        self.link.events.put(('snapshot',2,[2,10],frozenset({'workspace_leds_v2','approval_keys_v2'})))
        self.window._poll_link()
        self.edge(9, epoch=1)
        self.edge(10)
        self.edge(9)
        self.commit()
        self.assertEqual(self.c.spotify.keys, [])
        self.assertFalse(self.c.workspace_input.router.music)
        for key in (2,9,10): self.edge(key,False)
        self.edge(2)
        self.tap(10)
        self.commit()
        self.assertEqual(self.c.spotify.keys, [6])

    def test_music_released_in_queue_cancels_command_and_old_bridge_uses_legacy_display(self):
        self.edge(2)
        now = time.monotonic()
        self.link.events.put(('key',1,10,True,None,now))
        self.link.events.put(('key',1,2,False,None,now))
        self.window._poll_link()
        self.commit()
        self.assertEqual(self.c.spotify.keys, [])
        self.assertIsNone(self.link.workspace)
        self.c.workspace_input.capabilities |= {'workspace_leds_v2'}
        self.window._sync_link()
        self.assertIsNotNone(self.link.workspace)
        self.c.show_debug()
        self.window._sync_link()
        self.assertIsNone(self.link.workspace)

    def test_spotify_busy_or_failure_is_visible_without_retrying_or_changing_chat(self):
        original = self.c.chat_id
        self.edge(2)
        with patch.object(self.c.spotify, 'submit', return_value=False) as submit:
            self.tap(10)
            self.commit()
            self.commit()
            submit.assert_called_once_with(6)
        self.assertIn('busy', self.c.workspace_input.media_status)
        self.c.spotify.messages.append('Spotify control failed: no Spotify session.')
        self.window._poll_link()
        self.assertIn('no Spotify session', self.c.workspace_input.media_status)
        self.assertEqual(self.c.chat_id, original)
