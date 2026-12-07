"""Local speech protocol/process lifecycle; child fixtures never open audio."""
import base64
from pathlib import Path
import subprocess
import sys
import time
import unittest

from desktop.dictation_backend import LocalSpeechBackend, helper_command, smoke_helper, MAX_TEXT


class SpeechBackendTests(unittest.TestCase):
    def backend(self, ending="print('STOPPED',flush=True); print('TEXT '+__import__('base64').b64encode('Hello local voice'.encode()).decode(),flush=True)"):
        code = "import sys,time\nprint('AVAILABLE',flush=True)\nassert input() == 'START'\nprint('RECORDING en-GB',flush=True)\ncommand=input()\n" + ending
        b = LocalSpeechBackend([sys.executable,'-u','-c',code])
        self.addCleanup(b.close)
        return b
    def wait(self, backend, kind):
        deadline = time.monotonic()+4
        while time.monotonic() < deadline:
            for event in backend.poll():
                if event[1] == kind:
                    return event
                if event[1] == 'error':
                    self.fail('Unexpected speech error while waiting for '+kind+': '+event[2])
            time.sleep(.01)
        self.fail('Missing bounded speech event: '+kind)
    def joined(self,backend):
        backend.worker.join(2)
        self.assertFalse(backend.busy)
        self.assertIsNone(backend.process)

    def test_stop_then_transcript_and_no_overlap(self):
        b = self.backend()
        self.assertTrue(b.start(7))
        self.assertFalse(b.start(8))
        self.assertEqual(self.wait(b,'recording'),(7,'recording','en-GB'))
        b.stop()
        self.assertEqual(self.wait(b,'transcript'),(7,'transcript','Hello local voice'))
        self.joined(b)

    def test_early_release_never_starts_recognition(self):
        b = LocalSpeechBackend([sys.executable,'-u','-c',"import time; time.sleep(.15); print('AVAILABLE',flush=True); input()"])
        self.addCleanup(b.close)
        b.start(1)
        b.stop()
        self.assertEqual(self.wait(b,'error')[2],'early-release')
        self.joined(b)

    def test_cancel_kills_process_while_recording_and_during_preparation(self):
        for prepare in (True,False):
            with self.subTest(prepare=prepare):
                b = self.backend("time.sleep(20)")
                b.start(1)
                if not prepare:
                    self.wait(b,'recording')
                b.cancel()
                self.joined(b)
                self.assertFalse(any(kind == 'transcript' for _,kind,_ in b.poll()))

    def test_unsolicited_or_invalid_or_oversized_transcripts_fail_closed(self):
        # Generate long responses in the child, not in Windows' bounded argv.
        for expression in ("'not base64!'", "__import__('base64').b64encode(b'x'*6001).decode()", "'A'*34000"):
            with self.subTest(expression=expression):
                b = self.backend("print('TEXT '+("+expression+"),flush=True)")
                b.start(1)
                self.wait(b,'recording')
                b.stop()
                self.assertEqual(self.wait(b,'error')[2],'protocol')
                self.joined(b)
        b = LocalSpeechBackend([sys.executable,'-u','-c',"print('TEXT aGk=',flush=True)"])
        self.addCleanup(b.close)
        b.start(2)
        self.assertEqual(self.wait(b,'error')[2],'protocol')
        self.joined(b)

    def test_mic_errors_and_unexpected_exit_do_not_return_text(self):
        for code in ("print('ERROR permission',flush=True)", 'pass'):
            b = LocalSpeechBackend([sys.executable,'-u','-c',code])
            self.addCleanup(b.close)
            b.start(2)
            self.assertIn(self.wait(b,'error')[2],('permission','engine'))
            self.joined(b)

    def test_helper_command_is_fixed_and_contains_no_user_text(self):
        command = helper_command()
        self.assertIn('-NonInteractive',command)
        self.assertEqual(Path(command[command.index('-File')+1]).name,'dictation.ps1')
        self.assertTrue(Path(command[command.index('-File')+1]).is_file())
        with self.assertRaises(ValueError): helper_command('arbitrary command')

    @unittest.skipUnless(sys.platform == 'win32','Windows no-audio helper compilation')
    def test_real_helper_compiles_without_opening_a_microphone(self):
        marker = smoke_helper()
        self.assertIn(marker,('COMPILED','UNAVAILABLE'))
        print('Local speech no-audio helper check: '+marker)


if __name__ == '__main__': unittest.main()
