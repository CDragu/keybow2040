"""W8 snapshot storage/migration and verified text/image App Server inputs."""
import base64
from pathlib import Path
import sqlite3
import struct
from tempfile import TemporaryDirectory
import unittest
import zlib

from desktop.attachments import Attachment, validate_batch, validate_wire, MAX_TEXT, MAX_IMAGE
from desktop.history import HistoryStore
from desktop.core import SessionController
from desktop.codex_backend import CodexBackend
from desktop.tests.test_codex_backend import FakeTransport


def png():
    def chunk(kind,data):
        return struct.pack('!I',len(data))+kind+data+struct.pack('!I',zlib.crc32(kind+data)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('!2I5B',1,1,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(b'\x00\x00\xff\x00'))+chunk(b'IEND',b'')


class RichStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)/'history.sqlite3'
        self.h = HistoryStore(self.path)
        project = self.h.project(self.temp.name)
        self.chat = self.h.create_chat(project['id'],'Rich chat')
        self.other = self.h.create_chat(project['id'],'Other')
    def tearDown(self): self.h.close()

    def test_v1_migration_preserves_history_assignments_and_adds_empty_context(self):
        self.h.assign(2,self.chat)
        turn = self.h.begin_turn(self.chat,'Old request')
        self.h.snapshot(turn,'Old output','completed','Done')
        self.h.db.executescript('DROP TABLE attachments; DROP TABLE turn_details; DROP TABLE prompt_templates; PRAGMA user_version=1;')
        self.h.close(); self.h = HistoryStore(self.path)
        self.assertEqual(self.h.db.execute('PRAGMA user_version').fetchone()[0],2)
        self.assertEqual(self.h.slots()[2],self.chat)
        self.assertEqual(self.h.turns(self.chat)[0]['output'],'Old output')
        self.assertEqual(self.h.attachment_rows(self.chat),[])

    def test_snapshot_drafts_sent_copies_restart_and_delete_are_isolated(self):
        item = Attachment('code.py','text','text/plain',b'print("snapshot")')
        key = self.h.add_attachment(self.chat,item)
        turn = self.h.begin_turn(self.chat,'Explain',[key])
        self.assertEqual(len(self.h.attachment_rows(self.chat)),1)
        self.assertEqual(len(self.h.attachment_rows(self.chat,turn)),1)
        self.h.clear_draft_attachments(self.chat,[key])
        self.h.close(); self.h = HistoryStore(self.path)
        row = self.h.attachment_rows(self.chat,turn)[0]
        self.assertEqual(self.h.attachment(self.chat,row['id']),item)
        with self.assertRaises(ValueError): self.h.attachment(self.other,row['id'])
        self.assertIn(item.digest,self.h.export_markdown(self.chat))
        self.h.delete_chat(self.chat)
        self.assertEqual(self.h.db.execute('SELECT COUNT(*) FROM attachments').fetchone()[0],0)

    def test_foreign_or_changed_attachment_rolls_back_turn(self):
        key = self.h.add_attachment(self.chat,Attachment('one.txt','text','text/plain',b'one'))
        with self.assertRaises(ValueError): self.h.begin_turn(self.other,'Wrong chat',[key])
        self.assertEqual(self.h.turns(self.other),[])
        with self.h.db: self.h.db.execute('UPDATE attachments SET payload=? WHERE id=?',(b'changed',key))
        with self.assertRaises(ValueError): self.h.attachment(self.chat,key)

    def test_bounds_binary_validation_duplicate_and_embedded_only_images(self):
        for data in (b'\x00binary',b'\xffbad utf8',b'x'*(MAX_TEXT+1)):
            with self.assertRaises(ValueError): Attachment('file','text','text/plain',data)
        image = Attachment('image.png','image','image/png',png())
        self.assertEqual(base64.b64decode(image.wire()['url'].partition(',')[2]),png())
        with self.assertRaises(ValueError): validate_batch([image,image])
        with self.assertRaises(ValueError): validate_batch([Attachment(str(i),'text','text/plain',str(i).encode()) for i in range(5)])
        with self.assertRaises(ValueError): validate_wire([{'type':'image','url':'file:///private.png'}])
        with self.assertRaises(ValueError): validate_wire([{'type':'image','url':'https://remote/image.png'}])
        with self.assertRaises(ValueError): validate_wire([{'type':'command','command':'do something'}])

    def test_library_details_and_export_persist_without_executing(self):
        key = self.h.save_template('Review','Review this change; do not modify files.')
        self.h.save_template('Review','Updated prompt',key)
        with self.assertRaises(sqlite3.IntegrityError): self.h.save_template('review','Duplicate')
        with self.assertRaises(ValueError): self.h.save_template('Too long','x'*10001)
        turn = self.h.begin_turn(self.chat,'Question')
        activity = [{'id':'item','kind':'commandExecution','status':'completed','summary':'python tests','detail':'Exit code: 0'}]
        self.h.save_details(turn,activity,'@@\n-old\n+new\n```')
        self.h.close(); self.h = HistoryStore(self.path)
        self.assertEqual(self.h.templates()[0]['body'],'Updated prompt')
        self.assertEqual(self.h.details(self.chat,turn)[0],activity)
        self.assertIn('Reported diff',self.h.export_markdown(self.chat))
        self.h.delete_chat(self.chat)
        self.assertEqual(self.h.templates()[0]['id'],key)
        self.h.delete_template(key)
        self.assertEqual(self.h.templates(),[])


class RichBackendTests(unittest.TestCase):
    def ready(self,inputs=None):
        session = SessionController(str(Path.cwd()))
        backend = CodexBackend(session,process_factory=FakeTransport)
        self.addCleanup(backend.close)
        self.assertTrue(backend.start('Review context',attachment_inputs=inputs))
        wire = backend.transport
        return session,backend,wire
    def handshake(self,backend,wire):
        for msg in ({'id':1,'result':{}},{'id':2,'result':{'thread':{'id':'thread'}}},
                    {'id':3,'result':{'turn':{'id':'turn'}}}):
            wire.feed(msg); backend.poll()
    def notify(self,backend,wire,method,**params):
        wire.feed({'method':method,'params':{'threadId':'thread','turnId':'turn',**params}})
        backend.poll()

    def test_snapshots_use_verified_wire_schema_and_detach_from_caller(self):
        text = Attachment('source.py','text','text/plain',b'old content')
        image = Attachment('screen.png','image','image/png',png())
        inputs = [text.wire(),image.wire()]
        session,backend,wire = self.ready(inputs)
        inputs[0]['text'] = 'Changed after Send'
        self.handshake(backend,wire)
        sent = wire.sent[2][2]
        self.assertEqual(sent['input'][1:], [text.wire(),image.wire()])
        self.assertEqual(sent['sandboxPolicy'],{'type':'readOnly'})
        self.assertEqual(wire.responses,[])

    def test_tool_and_aggregated_diff_are_bound_to_thread_and_turn(self):
        session,backend,wire = self.ready(); self.handshake(backend,wire)
        self.notify(backend,wire,'turn/diff/updated',threadId='other',diff='Wrong thread')
        self.notify(backend,wire,'turn/diff/updated',turnId='other',diff='Wrong turn')
        self.assertEqual(session.diff,'')
        self.notify(backend,wire,'item/started',item={'id':'cmd','type':'commandExecution','command':'python tests','cwd':'/project','status':'inProgress'})
        self.notify(backend,wire,'item/completed',item={'id':'cmd','type':'commandExecution','command':'python tests','cwd':'/project','status':'completed','exitCode':0,'aggregatedOutput':'Tests passed'})
        self.assertEqual(len(session.activities),1)
        self.assertIn('Exit code: 0',session.activities[0]['detail'])
        self.assertIn('Tests passed',session.activities[0]['detail'])
        self.notify(backend,wire,'turn/diff/updated',diff='@@\n-a\n+b')
        self.assertEqual(session.diff,'@@\n-a\n+b')
        self.assertEqual(wire.responses,[])
        self.assertEqual(len(wire.sent),3)

    def test_multiple_markdown_stream_items_final_replacement_and_late_deltas(self):
        session,backend,wire = self.ready(); self.handshake(backend,wire)
        self.notify(backend,wire,'item/agentMessage/delta',itemId='a',delta='**Hello')
        self.notify(backend,wire,'item/completed',item={'id':'a','type':'agentMessage','text':'**Hello**'})
        self.notify(backend,wire,'item/agentMessage/delta',itemId='a',delta='Late duplicate')
        self.notify(backend,wire,'item/completed',item={'id':'b','type':'agentMessage','text':'```py\nprint(1)\n```'})
        self.assertEqual(session.output,'**Hello**\n\n```py\nprint(1)\n```')
        session.set_diff('x'*200001)
        self.assertIn('truncated',session.diff)
        session.activity('long','commandExecution','completed','long output','x'*4001)
        self.assertIn('truncated',session.activities[-1]['detail'])


if __name__ == '__main__': unittest.main()
