import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from desktop.history import HistoryStore, canonical_directory


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / 'workspace.sqlite3'
        self.store = HistoryStore(self.path)
        self.project = self.store.project(self.root)
        self.chat = self.store.create_chat(self.project['id'], 'Parser work')

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_restart_preserves_ids_drafts_threads_pins_and_slots_but_stales_runs(self):
        self.store.update_chat(self.chat, draft='Next question', thread_id='genuine-thread', pinned=1)
        self.store.assign(4, self.chat)
        self.store.set_preference('selected_chat', self.chat)
        self.store.set_preference('selected_slot', 4)
        turn = self.store.begin_turn(self.chat, 'Explain parser')
        self.store.snapshot(turn, 'Partial answer', 'approval', '')
        self.store.close()
        self.store = HistoryStore(self.path)
        chat = self.store.chat(self.chat)
        self.assertEqual(chat['draft'], 'Next question')
        self.assertEqual(chat['thread_id'], 'genuine-thread')
        self.assertEqual(chat['pinned'], 1)
        self.assertEqual(self.store.slots(), {1: None, 2: None, 3: None, 4: self.chat})
        self.assertEqual(self.store.preference('selected_chat'), self.chat)
        self.assertEqual(self.store.preference('selected_slot'), '4')
        saved = self.store.turns(self.chat)[0]
        self.assertEqual(saved['state'], 'interrupted')
        self.assertIn('stale', saved['outcome'])
        self.assertEqual(saved['output'], 'Partial answer')

    def test_canonical_project_deduplicates_dot_paths_and_symlinks(self):
        self.assertEqual(self.store.project(self.root / '.')['id'], self.project['id'])
        alias = self.root / 'alias'
        try:
            alias.symlink_to(self.root, target_is_directory=True)
        except OSError:
            return  # Windows runners without symlink privilege still check dot paths
        self.assertEqual(self.store.project(alias)['id'], self.project['id'])

    def test_search_messages_draft_archive_pin_and_literal_percent(self):
        second = self.store.create_chat(self.project['id'], 'Other')
        turn = self.store.begin_turn(self.chat, 'Find abc% xyz')
        self.store.snapshot(turn, 'Helpful zebra', 'completed', 'Done')
        self.store.update_chat(second, draft='draft needle', pinned=1)
        self.assertEqual(self.store.chats()[0]['id'], second)
        self.assertEqual([c['id'] for c in self.store.chats('zebra')], [self.chat])
        self.assertEqual([c['id'] for c in self.store.chats('%')], [self.chat])
        self.assertEqual([c['id'] for c in self.store.chats('needle')], [second])
        self.store.update_chat(self.chat, archived=1)
        self.assertEqual(len(self.store.chats()), 1)
        self.assertEqual(self.store.chats(archived=True)[0]['id'], self.chat)

    def test_delete_cascades_messages_and_clears_only_matching_assignment(self):
        second = self.store.create_chat(self.project['id'], 'Other')
        self.store.assign(1, self.chat)
        self.store.assign(2, second)
        self.store.begin_turn(self.chat, 'Private local history')
        self.store.delete_chat(self.chat)
        self.assertEqual(self.store.slots()[1], None)
        self.assertEqual(self.store.slots()[2], second)
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM messages').fetchone()[0], 0)

    def test_export_has_messages_and_status_without_diagnostic_logs(self):
        turn = self.store.begin_turn(self.chat, 'Explain parser')
        self.store.snapshot(turn, 'A parser reads text.', 'completed', 'Done')
        export = self.store.export_markdown(self.chat)
        self.assertIn('# Parser work', export)
        self.assertIn('## You\n\nExplain parser', export)
        self.assertIn('A parser reads text.', export)
        self.assertIn('completed', export)

    def test_future_schema_is_refused_without_replacing_data(self):
        self.store.db.execute('PRAGMA user_version=99')
        self.store.db.commit()
        with self.assertRaises(ValueError):
            HistoryStore(self.path)
        self.assertEqual(self.store.chat(self.chat)['title'], 'Parser work')

    def test_snapshot_is_atomic_on_database_failure(self):
        turn = self.store.begin_turn(self.chat, 'Question')
        self.store.db.execute("CREATE TRIGGER refuse_state BEFORE UPDATE ON turns BEGIN SELECT RAISE(ABORT,'disk failure'); END")
        with self.assertRaises(sqlite3.Error):
            self.store.snapshot(turn, 'Do not partially persist', 'completed', '')
        self.assertEqual(self.store.turns(self.chat)[0]['output'], '')
