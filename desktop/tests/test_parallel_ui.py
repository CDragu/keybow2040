from contextlib import closing
"""W3 concurrent execution, process isolation, reviews and selection regressions."""
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from desktop.app import MainWindow
from desktop.application import ApplicationController
from desktop.audit import ApprovalAudit
from desktop.core import Phase
from desktop.tests.test_codex_backend import FakeTransport
from desktop.tests.test_physical_ui import FakeLink
from desktop.tests.test_spotify_ui import FakeSpotify


class ParallelWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.service = ApplicationController(history_file=self.root/'history.sqlite3',
            audit=ApprovalAudit(self.root/'audit.sqlite3'), spotify=FakeSpotify())
        self.window = MainWindow(controller=self.service)
        self.window.auto_play.setChecked(False)
        self.service.real_backend.process_factory = FakeTransport
        self.service.show_workspace()
        self.app.processEvents()

    def tearDown(self):
        self.service.shutdown()
        for view in (self.service.workspace, self.window):
            if view:
                view.close()
                view.deleteLater()
        self.app.processEvents()
        self.temp.cleanup()

    def create(self, slot, *, directory=None, backend='simulator'):
        directory = Path(directory or self.root/f'project-{slot}')
        directory.mkdir(exist_ok=True)
        identity = self.service.create_chat(directory, f'Chat {slot}', backend)
        self.assertTrue(identity, self.service.workspace_error)
        self.assertTrue(self.service.assign_slot(slot), self.service.workspace_error)
        return identity, self.service.current_runtime

    def ready_real(self, runtime):
        wire = runtime.real.transport
        for reply in ({'id':1,'result':{}}, {'id':2,'result':{'thread':{'id':'same-thread'}}},
                      {'id':3,'result':{'turn':{'id':'same-turn'}}}):
            wire.feed(reply)
            runtime.real.poll()
        return wire

    def approval(self, runtime):
        wire = runtime.real.transport
        wire.feed({'method':'item/started','params':{'threadId':'same-thread','turnId':'same-turn',
            'item':{'id':'same-item','type':'commandExecution','command':'echo test','cwd':runtime.session.project}}})
        wire.feed({'id':55,'method':'item/commandExecution/requestApproval','params':{
            'threadId':'same-thread','turnId':'same-turn','itemId':'same-item','reason':'Review test',
            'availableDecisions':['accept','decline']}})
        runtime.real.poll()
        self.assertEqual(runtime.session.phase, Phase.APPROVAL)
        return runtime.session.request.request_id

    def test_four_turns_selection_output_cancel_error_and_fifth_rejection(self):
        contexts = []
        for slot in range(1,5):
            identity, runtime = self.create(slot)
            self.assertTrue(self.service.submit_chat(f'Task {slot}'))
            runtime.session.append_output(f'Answer {slot}')
            contexts.append((identity, runtime))
        self.assertEqual(self.service.active_count, 4)
        self.assertTrue(all(runtime.session.phase == Phase.WORKING for _,runtime in contexts))
        fifth = self.service.create_chat(self.root, 'Fifth saved chat', 'simulator')
        self.assertTrue(fifth)
        self.assertFalse(self.service.submit_chat('Fifth execution'))
        self.assertIn('Four turns', self.service.workspace_error)
        self.assertEqual(list(self.service.history.slots().values()), [c[0] for c in contexts])
        self.service.select_slot(2)
        self.assertIn('Answer 2', self.service.workspace.response.toPlainText())
        self.assertNotIn('Answer 1', self.service.workspace.response.toPlainText())
        self.window.cancel_turn()
        self.assertEqual(contexts[1][1].session.phase, Phase.CANCELLED)
        contexts[2][1].session.complete(False, 'Only third failed')
        self.assertEqual(contexts[0][1].session.phase, Phase.WORKING)
        self.assertEqual(contexts[3][1].session.phase, Phase.WORKING)
        self.service.flush_history()
        for n,(identity,runtime) in enumerate(contexts, 1):
            saved = self.service.history.turns(identity)[0]
            self.assertEqual(saved['output'], f'Answer {n}')
        self.assertEqual(self.service.history.turns(contexts[1][0])[0]['state'], 'cancelled')
        self.assertEqual(self.service.history.turns(contexts[2][0])[0]['state'], 'failed')

    def test_real_process_queues_and_rpc_ids_are_independent_and_error_isolated(self):
        contexts = []
        for slot in range(1,5):
            identity,runtime = self.create(slot, backend='real')
            self.assertTrue(self.service.submit_chat(f'Task {slot}'))
            wire = self.ready_real(runtime)
            contexts.append((identity,runtime,wire))
        self.assertEqual(len({id(wire) for _,_,wire in contexts}), 4)
        self.service.select_slot(1)
        for n,(_,runtime,wire) in enumerate(contexts,1):
            wire.feed({'method':'item/agentMessage/delta','params':{
                'threadId':'same-thread','turnId':'same-turn','delta':f'Only chat {n}'}})
        self.service.poll_backends()
        for n,(_,runtime,_) in enumerate(contexts,1):
            self.assertEqual(runtime.session.output, f'Only chat {n}')
        contexts[1][2].feed({'_closed':True})
        self.service.poll_backends()
        self.assertEqual(contexts[1][1].session.phase, Phase.FAILED)
        self.assertTrue(all(contexts[n][1].session.phase == Phase.WORKING for n in (0,2,3)))
        self.window.cancel_turn()
        self.assertEqual(contexts[0][2].sent[-1][1], 'turn/interrupt')
        self.assertFalse(any(method == 'turn/interrupt' for _,method,_ in contexts[3][2].sent))
        self.assertTrue(contexts[0][1].busy)  # lease stays until interrupted completion

    def test_same_tree_conflicts_in_both_policy_directions_but_readers_can_share(self):
        first,one = self.create(1, directory=self.root/'shared')
        self.service.submit_chat('Writer','workspace-write')
        second,two = self.create(2, directory=self.root/'shared')
        self.assertFalse(self.service.submit_chat('Reader'))
        self.assertIn('Project conflict', self.service.workspace_error)
        self.service.select_chat(first)
        self.window.cancel_turn()
        self.service.select_chat(second)
        self.assertTrue(self.service.submit_chat('Reader'))
        self.service.select_chat(first)
        self.assertFalse(self.service.submit_chat('Writer','workspace-write'))
        self.assertTrue(self.service.submit_chat('Another reader'))
        self.assertEqual(self.service.active_count, 2)

    def test_cancelled_real_writer_keeps_project_lease_until_server_finishes(self):
        first,one = self.create(1, directory=self.root/'shared', backend='real')
        self.service.submit_chat('Writer','workspace-write')
        wire = self.ready_real(one)
        self.window.cancel_turn()
        self.assertTrue(one.busy)
        second,two = self.create(2, directory=self.root/'shared')
        self.assertFalse(self.service.submit_chat('Must wait'))
        wire.feed({'id':wire.sent[-1][0], 'result':{}})
        self.service.poll_backends()
        self.assertTrue(one.busy)  # interrupt acknowledgement alone is insufficient
        wire.feed({'method':'turn/completed','params':{'threadId':'same-thread',
                   'turn':{'id':'same-turn','status':'interrupted'}}})
        self.service.poll_backends()
        self.assertFalse(one.busy)
        self.assertTrue(self.service.submit_chat('Now safe'))

    def test_running_slots_cannot_be_reassigned_archived_or_deleted(self):
        first,one = self.create(1)
        self.service.submit_chat('Busy')
        second,two = self.create(2)
        self.assertFalse(self.service.assign_slot(1, replace=True))
        self.service.select_chat(first)
        self.assertFalse(self.service.update_current_chat(archived=1))
        self.assertFalse(self.service.delete_current_chat())
        self.assertEqual(self.service.history.slots()[1], first)

    def test_background_simulator_timer_keeps_its_captured_target(self):
        first,one = self.create(1)
        self.window.auto_play.setChecked(True)
        self.window.scenario_picker.setCurrentIndex(self.window.scenario_picker.findData('success'))
        self.service.submit_chat('First auto task')
        second,two = self.create(2)
        self.window.auto_play.setChecked(False)
        self.service.submit_chat('Second task')
        QTest.qWait(950)
        self.assertEqual(one.session.phase, Phase.COMPLETED)
        self.assertEqual(two.session.phase, Phase.WORKING)
        self.assertEqual(self.service.chat_id, second)

    def test_concurrent_reviews_have_unique_tokens_expire_in_background_and_lock_all(self):
        contexts = []
        for slot in range(1,5):
            identity,runtime = self.create(slot, backend='real')
            self.service.submit_chat(f'Task {slot}')
            wire = self.ready_real(runtime)
            token = self.approval(runtime)
            contexts.append((identity,runtime,wire,token))
        self.assertEqual(len({token for _,_,_,token in contexts}),4)
        self.assertEqual(self.service.pending_count,4)
        for _,runtime,_,_ in contexts:
            self.assertIsNone(runtime.session.presented)
        # The same run/RPC ID in another chat must never match an old token.
        self.service.select_slot(2)
        one, two = contexts[0][1], contexts[1][1]
        two.session.mark_presented(two.session.run_id, contexts[1][3])
        self.assertFalse(two.real.decide('once', two.session.run_id, contexts[0][3]))
        self.assertEqual(contexts[1][2].responses, [])
        # A non-selected request still receives its two-minute timeout decline.
        expiry = one.real.active_approval.expires_at
        one.real.clock = lambda: expiry + 1
        self.service.poll_backends()
        self.assertIn((55,{'decision':'decline'}), contexts[0][2].responses)
        self.window._set_session_locked(True)
        for _,runtime,wire,_ in contexts[1:]:
            self.assertIn((55,{'decision':'decline'}), wire.responses)
            self.assertIsNone(runtime.session.presented)
        with closing(sqlite3.connect(self.root/'audit.sqlite3')) as db:
            sessions = {row[0] for row in db.execute('SELECT DISTINCT session_id FROM approval_events')}
        self.assertEqual(sessions,{runtime.session.identity for _,runtime,_,_ in contexts})

    def test_held_and_queued_legacy_stop_cannot_retarget_after_chat_selection(self):
        import time
        link = FakeLink()
        self.window.keybow_server = link
        link.events.put(('connected',1))
        link.events.put(('snapshot',1,[]))
        self.window._poll_link()
        first,one = self.create(1)
        self.service.submit_chat('Keep running')
        self.service.show_debug()
        link.events.put(('key',1,3,True,None,time.monotonic()))
        second,two = self.create(2)  # selection fences the old queued Stop
        self.service.submit_chat('Also running')
        QTest.qWait(30)
        link.events.put(('key',1,3,True,None,time.monotonic()))
        self.window._poll_link()
        self.assertEqual(one.session.phase,Phase.WORKING)
        self.assertEqual(two.session.phase,Phase.WORKING)
        link.events.put(('key',1,3,False,None,time.monotonic()))
        link.events.put(('key',1,3,True,None,time.monotonic()))
        self.window._poll_link()
        self.assertEqual(two.session.phase,Phase.CANCELLED)
        self.assertEqual(one.session.phase,Phase.WORKING)

    def test_history_write_error_still_allows_selecting_running_chats_to_stop(self):
        first,one = self.create(1)
        self.service.submit_chat('First task')
        second,two = self.create(2)
        self.service.submit_chat('Second task')
        self.service.history.db.execute('PRAGMA query_only=ON')
        self.service.save_draft('Triggers write error')
        self.assertTrue(self.service.history_error)
        self.assertTrue(self.service.select_chat(first))
        self.window.cancel_turn()
        self.assertEqual(one.session.phase,Phase.CANCELLED)
        self.assertEqual(two.session.phase,Phase.WORKING)

    def test_mouse_stop_and_send_capture_their_original_chat(self):
        first,one = self.create(1)
        self.service.submit_chat('First task')
        second,two = self.create(2)
        self.service.submit_chat('Second task')
        self.service.select_chat(first)
        stop = self.service.workspace.stop_button
        stop.pressed.emit()  # starts on first chat
        self.service.select_chat(second)
        stop.clicked.emit()  # must stop first, never second
        self.assertEqual(one.session.phase,Phase.CANCELLED)
        self.assertEqual(two.session.phase,Phase.WORKING)
        self.service.select_chat(first)
        workspace = self.service.workspace
        workspace.prompt.setPlainText('Do not retarget')
        workspace.send_button.pressed.emit()
        self.service.select_chat(second)
        workspace.send_button.clicked.emit()
        self.assertEqual(len(self.service.history.turns(second)),1)
        self.assertEqual(two.session.prompt,'Second task')

    def test_stale_stop_target_cannot_stop_a_new_turn_in_same_chat(self):
        identity,runtime = self.create(1)
        self.service.submit_chat('Old task')
        old = self.service.capture_turn_target()
        runtime.session.complete()
        self.assertTrue(self.service.submit_chat('New task'))
        self.assertFalse(self.service.cancel_target(old))
        self.assertEqual(runtime.session.phase,Phase.WORKING)
        self.assertEqual(runtime.session.prompt,'New task')

    def test_background_work_requires_quit_confirmation_when_selected_chat_is_idle(self):
        self.create(1)
        self.service.submit_chat('Background work')
        self.create(2)
        self.assertFalse(self.service.busy)
        self.assertTrue(self.service.any_busy)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.No) as prompt:
            self.assertFalse(self.service.request_quit())
            prompt.assert_called_once()
        self.assertFalse(self.service.closed)

    def test_restart_preserves_all_four_interrupted_transcripts_without_replay(self):
        identities = []
        for slot in range(1,5):
            identity,runtime = self.create(slot)
            identities.append(identity)
            self.service.submit_chat(f'Task {slot}')
            runtime.session.append_output(f'Partial {slot}')
            runtime.simulator.advance()
        self.service.shutdown()
        for view in (self.service.workspace, self.window):
            view.close()
            view.deleteLater()
        self.app.processEvents()
        self.service = ApplicationController(history_file=self.root/'history.sqlite3', spotify=FakeSpotify())
        self.window = MainWindow(controller=self.service)
        self.window.auto_play.setChecked(False)
        self.service.show_workspace()
        self.assertEqual(list(self.service.history.slots().values()),identities)
        for slot,identity in enumerate(identities,1):
            self.assertTrue(self.service.select_slot(slot))
            turn = self.service.history.turns(identity)[0]
            self.assertEqual(turn['state'],'interrupted')
            self.assertEqual(turn['output'],f'Partial {slot}')
            self.assertIsNone(self.service.session.request)
            self.assertIsNone(self.service.session.presented)
            self.assertIsNone(self.service.real_backend.transport)
        self.assertEqual(self.service.active_count,0)

    def test_four_actual_stdio_processes_keep_identical_rpc_ids_isolated(self):
        self.service.real_backend.process_factory = __import__('desktop.codex_backend',fromlist=['JsonRpcProcess']).JsonRpcProcess
        self.service.real_backend.command = [sys.executable,'-u','-m','desktop.tests.fake_app_server']
        contexts = []
        for slot in range(1,5):
            identity,runtime = self.create(slot, backend='real')
            self.service.submit_chat(f'Fake process {slot}')
            contexts.append(runtime)
        for _ in range(100):
            if all(r.session.phase == Phase.APPROVAL for r in contexts):
                break
            QTest.qWait(40)
        self.assertTrue(all(r.session.phase == Phase.APPROVAL for r in contexts))
        self.assertEqual(len({r.real.transport.process.pid for r in contexts}),4)
        self.assertEqual(len({r.session.request.request_id for r in contexts}),4)
        self.service.select_slot(3)
        selected = contexts[2]
        token = selected.session.request.request_id
        selected.session.mark_presented(selected.session.run_id,token)
        self.assertTrue(selected.real.decide('decline',selected.session.run_id,token))
        for _ in range(100):
            if selected.session.phase == Phase.COMPLETED:
                break
            QTest.qWait(40)
        self.assertEqual(selected.session.phase,Phase.COMPLETED)
        self.assertTrue(all(contexts[n].session.phase == Phase.APPROVAL for n in (0,1,3)))
        self.assertLessEqual(sum(r.real.transport is not None for r in self.service.all_runtimes()),4)
