"""W8 actual Qt previews/rendering with fake backend and screenshot surfaces."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import Qt, QUrl, QByteArray, QBuffer, QIODevice
from PySide6.QtGui import QTextDocument, QPixmap
from PySide6.QtWidgets import QApplication, QPlainTextEdit
from PySide6.QtTest import QTest
from desktop.app import MainWindow
from desktop.attachments import Attachment
from desktop.chat_view import ChatView
from desktop.rich_context import image_snapshot
from desktop.tests.test_rich_context import png
from desktop.tests.test_windows_hotkey import FakeDesktop
from desktop.tests.test_spotify_ui import FakeSpotify
from desktop.tests.test_codex_backend import FakeTransport


class RichContextUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])
    def setUp(self):
        self.temp = TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.w = MainWindow(spotify=FakeSpotify()); self.c = self.w.controller
        self.w.auto_play.setChecked(False); self.c.show_workspace()
        self.ids = []
        for slot in (1,2):
            self.ids.append(self.c.create_chat(self.root,f'Context chat {slot}','simulator'))
            self.c.assign_slot(slot)
        self.c.select_slot(1)
        self.c.quick.native = FakeDesktop()
    def tearDown(self):
        self.c.shutdown()
        for widget in (*self.c.rich.dialogs.values(),self.c.quick.dialog,self.c.workspace,self.w):
            if widget:
                widget.hide(); widget.deleteLater()
        self.app.processEvents()
    def context(self):
        d = self.c.rich.open_context()
        self.assertTrue(d)
        self.app.processEvents()
        return d

    def test_markdown_code_stream_and_external_resources_never_load(self):
        view = ChatView(); view.resize(600,300); view.show()
        try:
            view.render_chat([],fallback='**Bold**\n\n```python\nprint(1)')
            self.assertIn('Bold',view.toPlainText()); self.assertIn('print(1)',view.toPlainText())
            view.render_chat([],fallback='**Bold**\n\n```python\nprint(1)\n```\n\n<script>bad()</script>\n![remote](https://example.invalid/image.png)')
            self.assertNotIn('<script>',view.toHtml())
            self.assertIsNone(view.document().resource(QTextDocument.ImageResource,QUrl('file:///private/secret.png')))
            self.assertIsNone(view.document().resource(QTextDocument.ImageResource,QUrl('https://example.invalid/image.png')))
            with patch('PySide6.QtGui.QDesktopServices.openUrl') as opened:
                view.anchorClicked.emit(QUrl('file:///private/secret.txt'))
                opened.assert_not_called()
            self.assertFalse(view.openExternalLinks()); self.assertFalse(view.openLinks())
        finally: view.hide(); view.deleteLater()

    def test_file_preview_is_not_attached_until_commit_and_uses_original_bytes(self):
        path = self.root/'code.py'; path.write_text('old source',encoding='utf-8')
        d = self.context()
        with patch('desktop.rich_context.QFileDialog.getOpenFileName',return_value=(str(path),'')):
            d.pick_file()
        self.assertEqual(self.c.history.attachment_rows(self.ids[0]),[])
        self.assertEqual(d.preview.toPlainText(),'old source')
        path.write_text('changed on disk',encoding='utf-8')
        self.assertTrue(d.commit_candidate())
        row = self.c.history.attachment_rows(self.ids[0])[0]
        self.assertEqual(self.c.history.attachment(self.ids[0],row['id']).payload,b'old source')
        self.assertEqual(self.c.history.turns(self.ids[0]),[])

    def test_selection_and_new_run_invalidate_context_commit_and_prompt_insert(self):
        d = self.context(); d.offer(Attachment('a.txt','text','text/plain',b'private context'))
        d.body.setPlainText('Only for the captured chat')
        self.c.select_slot(2)
        self.assertFalse(d.commit_candidate()); d.insert_template()
        self.assertEqual(self.c.current_chat['draft'],'')
        self.assertEqual(self.c.history.attachment_rows(self.ids[1]),[])
        self.c.select_slot(1)
        self.c.submit_chat('Run changed')
        self.assertFalse(d.commit_candidate())

    def test_screenshot_click_previews_fake_monitor_without_auto_attach(self):
        d = self.context()
        screen = Mock(); pixmap = QPixmap(); self.assertTrue(pixmap.loadFromData(png()))
        screen.grabWindow.return_value = pixmap
        with patch('desktop.rich_context.QGuiApplication.screenAt',return_value=screen):
            d.capture_screen()
            QTest.qWait(260)
        screen.grabWindow.assert_called_once_with(0)
        self.assertEqual(self.c.history.attachment_rows(self.ids[0]),[])
        self.assertEqual(d.candidate.kind,'image')
        self.assertTrue(d.commit_candidate())
        self.assertEqual(len(self.c.history.attachment_rows(self.ids[0])),1)

    def test_images_decode_bounds_and_preview_format_are_explicit(self):
        snapshot = image_snapshot('tiny.png',png())
        self.assertEqual(snapshot.kind,'image'); self.assertLessEqual(len(snapshot.payload),512000)
        d = self.context(); d.offer(snapshot)
        self.assertFalse(d.image.pixmap().isNull())
        with self.assertRaises(ValueError): image_snapshot('bad.png',b'not an image')

    def test_attachment_change_after_send_press_rejects_until_reviewed(self):
        d = self.context(); d.offer(Attachment('a.txt','text','text/plain',b'one')); d.commit_candidate()
        workspace = self.c.workspace
        workspace.prompt.setPlainText('Explain these files')
        workspace.capture_message()
        self.c.history.add_attachment(self.ids[0],Attachment('b.txt','text','text/plain',b'two'))
        workspace.send()
        self.assertEqual(self.c.history.turns(self.ids[0]),[])
        workspace.capture_message(); workspace.send()
        turn = self.c.history.turns(self.ids[0])[0]
        self.assertEqual(len(self.c.history.attachment_rows(self.ids[0],turn['id'])),2)
        self.assertEqual(self.c.history.attachment_rows(self.ids[0]),[])
        self.assertIn('a.txt',workspace.response.toPlainText())

    def test_quick_send_transmits_snapshot_inputs_only_to_captured_runtime(self):
        chat = self.c.create_chat(self.root,'Wire context','real'); self.c.assign_slot(3)
        runtime = self.c.current_runtime; runtime.real.process_factory = FakeTransport
        item = Attachment('source.py','text','text/plain',b'print("review")')
        self.c.history.add_attachment(chat,item)
        self.c.history.add_attachment(chat,image_snapshot('image.png',png()))
        self.assertFalse(self.c.submit_chat('No invisible attachments from Debug'))
        self.assertTrue(self.c.quick.open())
        q = self.c.quick.dialog; q.prompt.setPlainText('Review attached snapshots')
        with patch.object(q,'isActiveWindow',return_value=True),patch.object(q.windows,'is_foreground',return_value=True):
            self.assertTrue(self.c.quick.submit())
        wire = runtime.real.transport
        self.c.select_slot(2)
        for msg in ({'id':1,'result':{}},{'id':2,'result':{'thread':{'id':'thread3'}}},
                    {'id':3,'result':{'turn':{'id':'turn3'}}}):
            wire.feed(msg); runtime.real.poll()
        inputs = wire.sent[2][2]['input']
        self.assertEqual(inputs[1],item.wire()); self.assertEqual(inputs[2]['type'],'image')
        self.assertEqual(self.c.chat_id,self.ids[1]); self.assertEqual(self.c.history.turns(self.ids[1]),[])
        self.assertEqual(wire.responses,[])

    def test_prompt_library_edits_draft_without_send_or_policy_change(self):
        d = self.context(); self.c.save_draft('Existing draft')
        d.title.setText('Review'); d.body.setPlainText('Find correctness issues and explain the tests.')
        d.save_new(); self.assertEqual(len(self.c.history.templates()),1)
        d.insert_template()
        self.assertEqual(self.c.current_chat['draft'],'Existing draft\n\nFind correctness issues and explain the tests.')
        self.assertTrue(self.c.workspace.read_only_radio.isChecked())
        self.assertEqual(self.c.history.turns(self.ids[0]),[])

    def test_activity_and_sent_snapshot_stay_pinned_and_never_apply_or_approve(self):
        self.c.history.add_attachment(self.ids[0],Attachment('sent.txt','text','text/plain',b'pinned snapshot'))
        self.c.submit_chat('Example',attachment_signature=self.c.attachment_signature())
        runtime = self.c.current_runtime
        runtime.session.activity('cmd','commandExecution','completed','python tests','Exit code: 0')
        runtime.session.set_diff('@@\n-old\n+new')
        self.c.flush_history()
        viewer = self.c.rich.open_activity()
        self.c.select_slot(2)
        self.assertIn('+new',viewer.diff.toPlainText())
        self.assertEqual(viewer.activity.topLevelItemCount(),1)
        viewer.attachments.setCurrentIndex(1)
        text = viewer.snapshot_preview.findChild(QPlainTextEdit)
        self.assertEqual(text.toPlainText(),'pinned snapshot'); self.assertTrue(text.isReadOnly())
        self.assertEqual(self.c.history.turns(self.ids[1]),[])
        self.assertFalse(any(button.text() in ('Approve','Apply') for button in viewer.findChildren(__import__('PySide6.QtWidgets',fromlist=['QPushButton']).QPushButton)))


if __name__ == '__main__': unittest.main()
