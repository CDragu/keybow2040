"""W2 persistence, selection and immutable execution target regressions."""
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication

from desktop.application import ApplicationController
from desktop.app import MainWindow
from desktop.core import Phase
from desktop.tests.test_codex_backend import FakeTransport
from desktop.tests.test_spotify_ui import FakeSpotify


class DurableWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.windows = []
        self.make_controller()

    def make_controller(self):
        self.service = ApplicationController(history_file=self.root / 'history.sqlite3', spotify=FakeSpotify())
        self.window = MainWindow(controller=self.service)
        self.windows.append(self.window)
        self.window.auto_play.setChecked(False)
        self.service.real_backend.process_factory = FakeTransport
        self.service.show_workspace()
        self.app.processEvents()
        return self.service

    def tearDown(self):
        for window in self.windows:
            window.controller.shutdown()
            for view in (window.controller.workspace, window):
                if view:
                    view.close()
                    view.deleteLater()
        self.app.processEvents()
        self.temp.cleanup()

    def create(self, backend='simulator', title='Parser'):
        return self.service.create_chat(self.root, title, backend)

    def feed(self, message):
        FakeTransport.instances[-1].feed(message)
        self.service.real_backend.poll()
        self.app.processEvents()

    def ready_real(self):
        self.feed({'id': 1, 'result': {}})
        self.feed({'id': 2, 'result': {'thread': {'id': 'durable-thread'}}})
        self.feed({'id': 3, 'result': {'turn': {'id': 'turn-1'}}})

    def test_ui_draft_and_assignment_restore_without_automatic_work(self):
        identity = self.create()
        self.service.assign_slot(3)
        self.service.workspace.prompt.setPlainText('Keep this draft')
        self.service.shutdown()
        self.make_controller()
        self.assertEqual(self.service.chat_id, identity)
        self.assertEqual(self.service.selected_slot, 3)
        self.assertEqual(self.service.history.slots()[3], identity)
        self.assertEqual(self.service.workspace.prompt.toPlainText(), 'Keep this draft')
        self.assertEqual(self.window.prompt_edit.toPlainText(), 'Keep this draft')
        self.assertEqual(self.service.session.phase, Phase.IDLE)
        self.assertIsNone(self.service.real_backend.transport)
        self.assertFalse(self.service.keybow_server.running)
        self.assertEqual(self.service.workspace.selected_sandbox(), 'read-only')

    def test_four_assignments_and_selected_identity_do_not_follow_search_indices(self):
        ids = []
        for slot in range(1, 5):
            identity = self.create(title=f'Chat {slot}')
            ids.append(identity)
            self.assertTrue(self.service.assign_slot(slot))
        self.service.select_slot(2)
        self.service.save_draft('Slot two draft')
        self.service.workspace.search.setText('Chat 4')
        self.assertEqual(self.service.chat_id, ids[1])
        self.service.shutdown()
        self.make_controller()
        self.assertEqual(list(self.service.history.slots().values()), ids)
        self.assertEqual(self.service.chat_id, ids[1])
        self.assertEqual(self.service.current_chat['draft'], 'Slot two draft')

    def test_unassigned_chat_cannot_execute_and_running_target_cannot_change(self):
        first = self.create(title='First')
        self.assertFalse(self.window.send_button.isEnabled())
        self.assertFalse(self.service.submit_chat('Needs assignment'))
        self.assertTrue(self.service.assign_slot(1))
        second = self.create(title='Second')
        self.service.assign_slot(2)
        self.service.select_chat(first)
        self.assertTrue(self.service.submit_chat('Success'))
        running = self.service.current_runtime
        self.assertTrue(self.service.select_chat(second))
        self.assertEqual(running.session.phase, Phase.WORKING)
        self.assertTrue(self.service.select_chat(first))
        self.assertFalse(self.service.assign_slot(2, replace=True))
        self.assertFalse(self.service.delete_current_chat())
        self.assertFalse(self.service.update_current_chat(archived=1))
        self.assertEqual(self.service.chat_id, first)
        self.window.cancel_turn()
        self.service.flush_history()
        self.assertEqual(self.service.history.turns(first)[0]['state'], 'cancelled')
        self.service.session.acknowledge()
        self.assertEqual(self.service.history.turns(first)[0]['state'], 'cancelled')
        self.assertTrue(self.service.select_chat(second))
        self.assertEqual(self.service.history.turns(second), [])

    def test_real_thread_is_persisted_then_resumed_after_restart(self):
        identity = self.create('real')
        self.service.assign_slot(1)
        self.assertTrue(self.service.submit_chat('Explain project', 'workspace-write'))
        self.ready_real()
        self.assertEqual(self.service.current_chat['thread_id'], 'durable-thread')
        self.feed({'method': 'item/agentMessage/delta', 'params': {
            'threadId': 'durable-thread', 'turnId': 'turn-1', 'delta': 'Saved answer'}})
        self.feed({'method': 'turn/completed', 'params': {
            'threadId': 'durable-thread', 'turn': {'id': 'turn-1', 'status': 'completed'}}})
        self.service.save_draft('A followup')
        self.service.shutdown()
        self.make_controller()
        self.assertEqual(self.service.chat_id, identity)
        self.assertIn('Saved answer', self.service.workspace.response.toPlainText())
        self.assertEqual(self.service.workspace.prompt.toPlainText(), 'A followup')
        self.assertTrue(self.service.submit_chat('A followup'))
        self.feed({'id': 1, 'result': {}})
        wire = FakeTransport.instances[-1]
        self.assertEqual(wire.sent[-1][1], 'thread/resume')
        self.assertEqual(wire.sent[-1][2]['threadId'], 'durable-thread')
        self.assertEqual(wire.sent[-1][2]['sandbox'], 'read-only')
        self.feed({'id': 2, 'result': {'thread': {'id': 'durable-thread', 'status': {'type': 'idle'}},
                                    'cwd': str(self.root.resolve())}})
        self.assertEqual(wire.sent[-1][1], 'turn/start')
        self.assertEqual(wire.sent[-1][2]['threadId'], 'durable-thread')
        self.assertEqual(len(self.service.history.turns(identity)), 2)

    def test_resume_failure_is_readonly_visible_and_new_chat_is_explicit(self):
        old = self.create('real')
        self.service.history.update_chat(old, thread_id='missing-thread')
        self.service.assign_slot(1)
        self.service.submit_chat('Continue existing chat')
        self.feed({'id': 1, 'result': {}})
        self.feed({'id': 2, 'error': {'code': -32601, 'message': 'Method not found'}})
        wire = FakeTransport.instances[-1]
        self.assertIn('read-only', self.service.current_chat['readonly_reason'])
        self.assertIn('resume failed', self.service.workspace.workspace_notice.text())
        self.assertTrue(self.service.workspace.prompt.isReadOnly())
        self.assertFalse(self.window.prompt_edit.isEnabled())
        self.assertFalse(self.window.send_button.isEnabled())
        self.assertFalse(self.service.submit_chat('Do not create replacement thread'))
        self.assertFalse(any(method == 'thread/start' for _, method, _ in wire.sent))
        new = self.create('real', title='Explicit new chat')
        self.assertNotEqual(new, old)
        self.assertIsNone(self.service.current_chat['thread_id'])

    def test_restart_stales_approval_and_retains_partial_output_without_replay(self):
        identity = self.create()
        self.service.assign_slot(1)
        self.service.submit_chat('Ask for approval')
        self.service.session.append_output('Partial content')
        self.service.backend.advance()
        self.assertEqual(self.service.session.phase, Phase.APPROVAL)
        self.service.flush_history()
        self.service.shutdown()
        self.make_controller()
        self.assertIsNone(self.service.session.request)
        self.assertIsNone(self.service.session.presented)
        self.assertIsNone(self.window._physical_arm)
        self.assertEqual(self.service.session.phase, Phase.IDLE)
        self.assertEqual(self.service.history.turns(identity)[0]['state'], 'interrupted')
        self.assertIn('Partial content', self.service.workspace.response.toPlainText())

    def test_simulator_identity_cannot_be_changed_to_real_in_debug(self):
        self.create()
        self.window.mode_picker.setCurrentIndex(self.window.mode_picker.findData('real'))
        self.assertEqual(self.service.mode, 'simulator')
        self.assertEqual(self.window.mode_picker.currentData(), 'simulator')
        self.service.assign_slot(1)
        self.window.prompt_edit.setPlainText('Simulate only')
        self.window.send_prompt()
        self.assertIsNone(self.service.real_backend.transport)

    def test_new_chat_resets_write_policy_and_fifth_saved_chat_does_not_reshuffle(self):
        ids = []
        for slot in range(1,5):
            ids.append(self.create(title=f'Assigned {slot}'))
            self.service.assign_slot(slot)
        self.service.workspace.write_radio.setChecked(True)
        fifth = self.create(title='Saved but inactive')
        self.assertEqual(self.service.workspace.selected_sandbox(), 'read-only')
        self.assertEqual(list(self.service.history.slots().values()), ids)
        self.assertNotIn(fifth, self.service.history.slots().values())
        self.assertFalse(self.service.submit_chat('Needs explicit assignment'))
        self.assertEqual(len(self.service.history.chats()), 5)

    def test_history_write_failure_blocks_new_turns_and_preserves_draft(self):
        self.create()
        self.service.assign_slot(1)
        self.service.save_draft('Previously saved')
        self.service.history.db.execute('PRAGMA query_only=ON')
        self.assertFalse(self.service.submit_chat('Must not execute'))
        self.assertIn('New turns are disabled', self.service.history_error)
        self.assertEqual(self.service.current_chat['draft'], 'Previously saved')
        self.assertEqual(self.service.session.phase, Phase.IDLE)
        self.assertIsNone(self.service.real_backend.transport)

    def test_composer_radio_policy_is_exclusive_and_send_uses_selected_policy(self):
        self.create('real')
        self.service.assign_slot(1)
        workspace = self.service.workspace
        self.assertTrue(workspace.read_only_radio.isChecked())
        workspace.write_radio.click()
        self.assertTrue(workspace.write_radio.isChecked())
        self.assertFalse(workspace.read_only_radio.isChecked())
        workspace.prompt.setPlainText('Explain this project')
        workspace.send_button.click()
        self.assertEqual(self.service.real_backend.sandbox, 'workspace-write')
        self.assertEqual(self.service.session.prompt, 'Explain this project')
        self.assertFalse(workspace.write_radio.isEnabled())
        self.assertFalse(workspace.read_only_radio.isEnabled())
        self.window.cancel_turn()
        self.create('real', title='Another chat')
        self.assertTrue(workspace.read_only_radio.isChecked())
        self.assertFalse(workspace.write_radio.isChecked())

    def test_archive_delete_and_reassignment_require_no_running_work(self):
        first = self.create(title='First')
        self.service.assign_slot(1)
        second = self.create(title='Second')
        self.assertFalse(self.service.assign_slot(1))
        self.assertEqual(self.service.history.slots()[1], first)
        self.assertTrue(self.service.assign_slot(1, replace=True))
        self.service.update_current_chat(archived=1)
        self.assertIsNone(self.service.history.slots()[1])
        self.assertFalse(self.service.submit_chat('Archived'))
        self.service.update_current_chat(archived=0)
        self.assertTrue(self.service.delete_current_chat())
        self.assertEqual(self.service.history.chats()[0]['id'], first)
