"""Resume must keep exact durable identity and fail closed without thread/start."""
from pathlib import Path
import unittest
from desktop.codex_backend import CodexBackend
from desktop.core import Phase, SessionController
from desktop.tests.test_codex_backend import FakeTransport


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.session = SessionController(str(Path.cwd()))
        self.backend = CodexBackend(self.session, process_factory=FakeTransport)
        self.backend.restore_thread('persisted-thread')
        self.backend.start('Follow up')
        self.wire = FakeTransport.instances[-1]
        self.wire.feed({'id': 1, 'result': {}})
        self.backend.poll()

    def tearDown(self):
        self.backend.close()

    def test_resume_exact_thread_and_readonly_then_start_followup(self):
        self.assertEqual(self.wire.sent[1][1], 'thread/resume')
        params = self.wire.sent[1][2]
        self.assertEqual(params, {'threadId': 'persisted-thread', 'cwd': str(Path.cwd()),
                                 'approvalPolicy': 'on-request', 'sandbox': 'read-only'})
        self.wire.feed({'id': 2, 'result': {'thread': {'id': 'persisted-thread', 'status': {'type': 'idle'}}, 'cwd': str(Path.cwd())}})
        self.backend.poll()
        self.assertEqual(self.wire.sent[-1][1], 'turn/start')
        self.assertEqual(self.wire.sent[-1][2]['threadId'], 'persisted-thread')
        self.assertEqual(self.wire.sent[-1][2]['sandboxPolicy'], {'type': 'readOnly'})

    def test_missing_method_and_mismatched_thread_or_project_never_start_new_thread(self):
        for result in ({'error': {'code': -32601, 'message': 'Method not found'}},
                       {'result': {'thread': {'id': 'different'}, 'cwd': str(Path.cwd())}},
                       {'result': {'thread': {'id': 'persisted-thread', 'status': {'type': 'idle'}}, 'cwd': str(Path.cwd().parent)}},
                       {'result': {'thread': {'id': 'persisted-thread', 'status': {'type': 'active', 'activeFlags': []}}, 'cwd': str(Path.cwd())}},
                       {'result': None}):
            with self.subTest(result=result):
                session = SessionController(str(Path.cwd()))
                backend = CodexBackend(session, process_factory=FakeTransport)
                backend.restore_thread('persisted-thread')
                backend.start('Do not silently create a new thread')
                wire = FakeTransport.instances[-1]
                wire.feed({'id': 1, 'result': {}})
                wire.feed({'id': 2, **result})
                backend.poll()
                self.assertEqual(session.phase, Phase.FAILED)
                self.assertIn('read-only', backend.resume_error)
                self.assertFalse(any(method in ('thread/start','turn/start') for _, method, _ in wire.sent))
                session.acknowledge()
                self.assertFalse(backend.start('Retry must be explicit'))
                backend.close()

    def test_cancel_before_resume_reply_does_not_start_a_turn(self):
        self.backend.cancel()
        self.assertFalse(self.backend.callbacks)
        self.assertIsNone(self.backend.transport)
        self.wire.feed({'id': 2, 'result': {'thread': {'id': 'persisted-thread', 'status': {'type': 'idle'}}, 'cwd': str(Path.cwd())}})
        self.backend.poll()
        self.assertEqual(self.session.phase, Phase.CANCELLED)
        self.assertFalse(any(method == 'turn/start' for _, method, _ in self.wire.sent))
