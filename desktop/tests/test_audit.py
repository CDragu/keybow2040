from contextlib import closing
"""Existing V1 audit rows survive the W3 session identity migration."""
from pathlib import Path
import sqlite3
import tempfile
import unittest

from desktop.audit import ApprovalAudit
from desktop.codex_backend import ApprovalBinding


class AuditMigrationTests(unittest.TestCase):
    def test_old_rows_preserved_and_new_decisions_have_session_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'approvals.sqlite3'
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("""CREATE TABLE approval_events (
                    id INTEGER PRIMARY KEY, utc TEXT DEFAULT 'old-time', instance TEXT,
                    generation INTEGER, thread_id TEXT, turn_id TEXT, item_id TEXT,
                    rpc_id, kind TEXT, event TEXT, source TEXT, decision TEXT)""")
                db.execute("INSERT INTO approval_events(instance,event) VALUES('old-instance','old-event')")
            audit = ApprovalAudit(path)
            binding = ApprovalBinding('token',1,'thread','turn','item',55,'Command',120,'chat:runtime')
            audit.record(binding,'decision sent','desktop','accept')
            with closing(sqlite3.connect(path)) as db, db:
                rows = db.execute('SELECT instance,event,session_id FROM approval_events ORDER BY id').fetchall()
            self.assertEqual(rows[0],('old-instance','old-event',''))
            self.assertEqual(rows[1],(audit.instance,'decision sent','chat:runtime'))
