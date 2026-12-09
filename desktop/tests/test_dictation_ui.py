"""W7 fake microphone/transcription tests across real UI and physical routing."""
import os
from pathlib import Path
import sqlite3
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from desktop.app import MainWindow
from desktop.tests.test_key_router import Clock
from desktop.tests.test_physical_ui import FakeLink
from desktop.tests.test_windows_hotkey import FakeDesktop
from desktop.tests.test_spotify_ui import FakeSpotify


class FakeSpeech:
    supported = True
    def __init__(self):
        self.events, self.starts, self.stops = [], [], []
        self.cancelled = 0
        self.token = None
    def start(self, token):
        self.starts.append(token)
        self.token = token
        return True
    def stop(self): self.stops.append(self.token)
    def cancel(self): self.cancelled += 1
    def close(self): self.cancel()
    def poll(self):
        events,self.events = self.events,[]
        return events
    def emit(self,kind,value='',token=None): self.events.append((token or self.token,kind,value))


class DictationUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])
    def setUp(self):
        self.w = MainWindow(spotify=FakeSpotify())
        self.c = self.w.controller
        self.w.auto_play.setChecked(False)
        self.c.show_workspace()
        self.ids = []
        for slot in (1,2):
            self.ids.append(self.c.create_chat(Path.cwd(),f'Voice chat {slot}','simulator'))
            self.c.assign_slot(slot)
        self.c.select_slot(1)
        self.voice = self.c.dictation
        self.backend = FakeSpeech()
        self.voice.backend = self.backend
        self.clock = Clock()
        self.voice.clock = self.clock
        self.c.quick.native = FakeDesktop()
        self.d = self.c.quick.ensure_dialog()
        for obj,name in ((self.d,'isActiveWindow'),(self.d.windows,'is_foreground')):
            p = patch.object(obj,name,return_value=True)
            p.start(); self.addCleanup(p.stop)
    def tearDown(self):
        self.c.shutdown()
        for widget in (self.voice.settings,self.d,self.c.workspace,self.w):
            if widget:
                widget.hide(); widget.deleteLater()
        self.app.processEvents()
    def start(self, source='button'):
        self.voice.configure(True)
        token = self.voice.start(self.c.current_runtime,source)
        self.assertIsNotNone(token,self.voice.message)
        self.backend.emit('recording','en-GB')
        self.voice.poll()
        self.assertEqual(self.voice.state,'recording')
        return token
    def connect(self):
        self.link = FakeLink()
        self.w.keybow_server = self.link
        self.link.events.put(('connected',1))
        self.link.events.put(('snapshot',1,[],frozenset({'approval_keys_v2','workspace_leds_v2'})))
        self.c._poll_link()
        QTest.qWait(35)
    def edge(self,key,down=True,age=0):
        QTest.qWait(35)
        self.link.events.put(('key',1,key,down,None,time.monotonic()-age))
        self.c._poll_link()
    def test_opt_in_and_missing_platform_never_open_microphone(self):
        self.assertIsNone(self.voice.start(self.c.current_runtime))
        self.assertEqual(self.backend.starts,[])
        self.voice.configure(True)
        self.backend.supported = False
        self.assertIsNone(self.voice.start(self.c.current_runtime))
        self.assertEqual(self.backend.starts,[])
        self.assertIn('Windows',self.voice.message)

    def test_workspace_mic_transcribes_inline_only_when_enabled(self):
        workspace = self.c.workspace
        self.assertTrue(workspace.mic_button.isHidden())
        self.assertEqual(workspace.voice_settings.y(), workspace.chats_button.y())
        workspace.prompt.setPlainText('Existing request')
        self.voice.configure(True)
        self.assertTrue(workspace.mic_button.isVisible())
        QTest.mousePress(workspace.mic_button, Qt.LeftButton)
        self.assertEqual(len(self.backend.starts), 1)
        self.assertFalse(self.d.isVisible())
        self.assertFalse(workspace.send_button.isEnabled())

        self.backend.emit('recording', 'en-GB')
        self.voice.poll()
        self.assertIn('Recording locally', workspace.voice_status.text())
        QTest.mouseRelease(workspace.mic_button, Qt.LeftButton)
        self.assertEqual(self.backend.stops, self.backend.starts)
        self.backend.emit('transcript', 'Add a test')
        self.voice.poll()

        self.assertEqual(workspace.prompt.toPlainText(), 'Existing request\nAdd a test')
        self.assertEqual(self.c.current_chat['draft'], 'Existing request\nAdd a test')
        self.assertFalse(self.c.busy)
        self.assertFalse(self.d.isVisible())
        self.assertTrue(workspace.send_button.isEnabled())
        self.voice.configure(False)
        self.assertTrue(workspace.mic_button.isHidden())
        self.assertTrue(workspace.voice_status.isHidden())

    def test_hiding_workspace_cancels_held_mic_and_discards_late_speech(self):
        workspace = self.c.workspace
        workspace.prompt.setPlainText('Keep this draft')
        self.voice.configure(True)
        QTest.mousePress(workspace.mic_button, Qt.LeftButton)
        self.assertTrue(self.voice.active)
        workspace.hide()
        self.assertFalse(self.voice.active)
        self.assertEqual(self.backend.cancelled, 1)
        self.backend.emit('transcript', 'Discard this')
        self.voice.poll()
        self.assertEqual(self.c.current_chat['draft'], 'Keep this draft')

    def test_release_transcribes_into_editable_existing_draft_without_send(self):
        self.c.save_draft('Existing request')
        token = self.start()
        self.assertFalse(self.d.send.isEnabled())
        self.assertFalse(self.c.submit_chat('Must not start while recording'))
        self.voice.stop(token)
        self.backend.emit('stopped')
        self.voice.poll()
        self.assertIn('Microphone off',self.voice.message)
        self.backend.emit('transcript','Add tests for this change.')
        self.voice.poll()
        self.assertEqual(self.c.history.chat(self.ids[0])['draft'],'Existing request\nAdd tests for this change.')
        self.assertEqual(self.d.prompt.toPlainText(),'Existing request\nAdd tests for this change.')
        self.assertFalse(self.d.prompt.isReadOnly())
        self.assertEqual(self.c.history.turns(self.ids[0]),[])
        self.d.prompt.setPlainText('Edited transcription')
        self.assertTrue(self.c.quick.submit())
        self.assertEqual(self.c.history.turns(self.ids[0])[0]['prompt'],'Edited transcription')
        self.assertEqual(self.c.current_runtime.sandbox,'read-only')

    def test_hardware_hold_release_and_snapshot_keys_are_fresh(self):
        self.connect(); self.voice.configure(True)
        self.edge(1)
        QTest.qWait(130)
        self.c._poll_link()
        self.assertEqual(len(self.backend.starts),1)
        self.backend.emit('recording','en-GB'); self.voice.poll()
        self.edge(1,False)
        self.assertEqual(self.backend.stops,self.backend.starts)
        self.backend.emit('transcript','Physical dictation')
        self.voice.poll()
        self.assertEqual(self.c.history.chat(self.ids[0])['draft'],'Physical dictation')
        self.link.events.put(('snapshot',1,[1],frozenset({'approval_keys_v2'})))
        self.c._poll_link()
        self.edge(1)
        QTest.qWait(130)
        self.assertEqual(len(self.backend.starts),1)

    def test_late_text_cannot_cross_selection_run_or_mode_changes(self):
        for change in ('selection','run','mode'):
            with self.subTest(change=change):
                self.c.show_workspace(); self.c.select_slot(1)
                token = self.start()
                if change == 'selection': self.c.select_slot(2)
                elif change == 'mode': self.c.show_debug()
                else:
                    self.c.session.run_id += 1
                    self.voice.check_context()
                self.backend.emit('transcript','Wrong target',token.serial)
                self.voice.poll()
                self.assertFalse(self.voice.active)
                self.assertEqual(self.c.history.chat(self.ids[0])['draft'],'')
                self.assertEqual(self.c.history.chat(self.ids[1])['draft'],'')

    def test_music_lock_escape_and_disable_discard_audio_and_late_results(self):
        self.connect()
        for action in ('music','lock','escape','disable'):
            with self.subTest(action=action):
                self.w._set_session_locked(False)
                self.edge(2,False)
                token = self.start()
                if action == 'music': self.edge(2)
                elif action == 'lock': self.w._set_session_locked(True)
                elif action == 'escape': self.c.quick.hide(restore=False)
                else: self.voice.configure(False)
                self.backend.emit('transcript','Discard this',token.serial)
                self.voice.poll()
                self.assertFalse(self.voice.active)
                self.assertEqual(self.c.history.chat(self.ids[0])['draft'],'')

    def test_disconnect_while_finishing_discards_physical_transcript(self):
        self.connect()
        token = self.start(source='Pi')
        self.voice.stop(token)
        self.link.connected = False
        self.link.events.put(('disconnected',1))
        self.c._poll_link()
        self.backend.emit('transcript','Too late',token.serial)
        self.voice.poll()
        self.assertFalse(self.voice.active)
        self.assertEqual(self.c.history.chat(self.ids[0])['draft'],'')

    def test_late_previous_capture_cannot_write_into_new_capture_of_same_chat(self):
        first = self.start()
        self.voice.stop(first)
        self.voice.cancel()
        second = self.start()
        self.voice.stop(second)
        self.backend.emit('transcript','Old capture',first.serial)
        self.voice.poll()
        self.assertEqual(self.c.current_chat['draft'],'')
        self.assertTrue(self.voice.active)
        self.backend.emit('transcript','New capture',second.serial)
        self.voice.poll()
        self.assertEqual(self.c.current_chat['draft'],'New capture')

    def test_ui_recording_works_without_pi_and_lost_hold_is_bounded(self):
        token = self.start()
        self.clock.advance(30)
        self.voice.poll()
        self.assertFalse(self.voice.active)
        self.assertIn('30-second',self.voice.message)
        token = self.start()
        self.voice.stop(token)
        self.clock.advance(22)
        self.voice.poll()
        self.assertFalse(self.voice.active)
        self.assertIn('timed out',self.voice.message)

    def test_permission_failure_empty_result_and_recording_result_preserve_draft(self):
        self.c.save_draft('Keep typed text')
        token = self.start()
        self.backend.emit('error','permission')
        self.voice.poll()
        self.assertIn('denied',self.voice.message)
        token = self.start()
        self.voice.stop(token)
        self.backend.emit('transcript','')
        self.voice.poll()
        self.assertEqual(self.c.history.chat(self.ids[0])['draft'],'Keep typed text')
        token = self.start()
        self.backend.emit('transcript','Unsolicited')
        self.voice.poll()
        self.assertFalse(self.voice.active)
        self.assertEqual(self.c.history.chat(self.ids[0])['draft'],'Keep typed text')

    def test_new_edits_are_appended_to_and_save_failure_keeps_copyable_transcript(self):
        token = self.start()
        self.c.save_draft('Typed during recording')
        self.voice.stop(token)
        self.backend.emit('transcript','Spoken addition')
        self.voice.poll()
        self.assertEqual(self.c.current_chat['draft'],'Typed during recording\nSpoken addition')
        token = self.start()
        self.voice.stop(token)
        with patch.object(self.c.history,'update_chat',side_effect=sqlite3.OperationalError('disk full')):
            self.backend.emit('transcript','Unsaved voice')
            self.voice.poll()
        self.assertIn('Unsaved voice',self.d.prompt.toPlainText())
        self.assertNotIn('Unsaved voice',self.c.current_chat['draft'])
        self.assertFalse(self.d.send.isEnabled())

    def test_software_button_retains_release_and_cancel_is_idempotent(self):
        self.voice.configure(True)
        self.c.quick.open()
        button = self.d.voice.hold
        QTest.mousePress(button,Qt.LeftButton)
        self.assertTrue(self.voice.active)
        self.assertTrue(button.isEnabled())
        self.backend.emit('recording','en-GB'); self.voice.poll()
        QTest.mouseRelease(button,Qt.LeftButton)
        self.assertEqual(len(self.backend.stops),1)
        self.voice.cancel(); self.voice.cancel()
        self.backend.emit('transcript','Cancelled')
        self.voice.poll()
        self.assertEqual(self.c.current_chat['draft'],'')

    def test_shutdown_kills_backend_and_no_audio_is_persisted(self):
        self.start()
        self.c.shutdown()
        self.assertFalse(self.voice.active)
        self.assertGreater(self.backend.cancelled,0)

    def test_escape_stops_microphone_even_when_typed_draft_cannot_be_saved(self):
        self.start()
        with patch.object(self.c.history,'update_chat',side_effect=sqlite3.OperationalError('disk full')):
            self.d.prompt.setPlainText('Unsaved typed text')
        self.assertFalse(self.c.quick.hide())
        self.assertFalse(self.voice.active)
        self.assertGreater(self.backend.cancelled,0)
        self.assertEqual(self.d.prompt.toPlainText(),'Unsaved typed text')


if __name__ == '__main__': unittest.main()
