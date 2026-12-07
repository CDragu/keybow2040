"""Replaceable local recognition adapter. Worker owns one bounded helper process."""
import base64
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import time

MAX_TEXT = 6000
MAX_LINE = 33000
ERRORS = {
    'no-recognizer': 'No local Windows speech engine is installed. Install a Windows speech language, or use typed input.',
    'permission': 'Microphone access was denied. Check Windows microphone privacy permissions for desktop apps.',
    'microphone': 'The default microphone is unavailable. Check the input device and Windows microphone permissions.',
    'engine': 'The local speech engine could not start. Check installed Windows speech languages; typed input still works.',
    'timeout': 'Local recognition timed out. Your existing draft is unchanged.',
    'limit': 'The 30-second recording limit was reached. Release Speak and try a shorter request.',
    'text-limit': 'The transcript was too long. Try a shorter request; your existing draft is unchanged.',
    'protocol': 'The local speech helper returned an invalid response. Recording was stopped.',
    'early-release': 'Speak was released before the microphone was ready. Hold until the recording indicator appears.',
}


def helper_command(mode='Run'):
    if mode not in ('Run','Smoke'):
        raise ValueError('Invalid speech helper mode.')
    root = Path(os.environ.get('SystemRoot', r'C:\Windows'))
    return [str(root/'System32/WindowsPowerShell/v1.0/powershell.exe'), '-NoLogo', '-NoProfile',
            '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
            str(Path(__file__).parent/'native/dictation.ps1'), '-Mode', mode]


def smoke_helper():
    """Compile packaged C# without constructing an engine or opening audio."""
    result = subprocess.run(helper_command('Smoke'), capture_output=True, timeout=20,
                            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    marker = result.stdout.decode('ascii',errors='replace').strip()
    if result.returncode or marker not in ('COMPILED','UNAVAILABLE'):
        raise RuntimeError('Packaged local dictation helper failed its no-audio smoke check.')
    return marker


class LocalSpeechBackend:
    """Finite start/stop/cancel/poll adapter; never uploads or persists audio.

    Commands/process factory are injectable only for hardware-free fixtures.
    Cancellation kills the in-process recognizer, including during preparation.
    """
    def __init__(self, command=None, process_factory=subprocess.Popen, clock=time.monotonic):
        self.supported = command is not None or sys.platform == 'win32'
        self.command = command
        self.factory, self.clock = process_factory, clock
        self.events = queue.Queue(maxsize=32)
        self.worker = None
        self.process = None
        self.lock = threading.Lock()
        self.cancelled = threading.Event()
        self.stopped = threading.Event()

    @property
    def busy(self):
        return self.worker is not None and self.worker.is_alive()

    def start(self, token):
        if not self.supported or self.busy:
            return False
        self.cancelled = threading.Event()
        self.stopped = threading.Event()
        self.worker = threading.Thread(target=self._run,args=(token,),daemon=True,name='keybow-local-speech')
        self.worker.start()
        return True

    def stop(self):
        self.stopped.set()

    def cancel(self):
        self.cancelled.set()
        with self.lock:
            process = self.process
            if process is not None and process.poll() is None:
                try:
                    process.kill()
                except OSError:
                    pass

    def poll(self):
        items = []
        while True:
            try:
                items.append(self.events.get_nowait())
            except queue.Empty:
                return items

    def _emit(self, token, kind, value=''):
        try:
            self.events.put_nowait((token,kind,value))
        except queue.Full:
            self.cancel()

    def _run(self, token):
        process = None
        reader = None
        cancelled, stopped = self.cancelled, self.stopped
        try:
            process = self.factory(self.command or helper_command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, bufsize=0, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            with self.lock:
                self.process = process
            lines = queue.Queue(maxsize=8)
            def read():
                try:
                    while True:
                        line = process.stdout.readline(MAX_LINE + 1)
                        if len(line) > MAX_LINE:
                            line = b'ERROR protocol\n'
                        lines.put(line, timeout=.2)
                        if not line or line == b'ERROR protocol\n':
                            return
                except (OSError, ValueError, queue.Full):
                    if not cancelled.is_set():
                        self._emit(token,'error','protocol')
                    cancelled.set()
            reader = threading.Thread(target=read,daemon=True,name='keybow-speech-reader')
            reader.start()
            available = recording = stopping = False
            deadline = self.clock() + 15
            while not cancelled.is_set():
                if self.clock() >= deadline:
                    self._emit(token,'error','timeout')
                    return
                if stopped.is_set() and not recording:
                    self._emit(token,'error','early-release')
                    return
                if stopped.is_set() and not stopping:
                    process.stdin.write(b'STOP\n'); process.stdin.flush()
                    stopping = True
                    deadline = self.clock() + 20
                try:
                    raw = lines.get(timeout=.02)
                except queue.Empty:
                    continue
                line = raw.decode('ascii',errors='strict').rstrip('\r\n')
                if line == 'AVAILABLE' and not available:
                    available = True
                    if cancelled.is_set() or stopped.is_set():
                        return
                    process.stdin.write(b'START\n'); process.stdin.flush()
                elif line.startswith('RECORDING ') and available and not recording:
                    culture = line.partition(' ')[2]
                    if not re.fullmatch(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{2,8}){0,2}',culture):
                        raise ValueError('Invalid culture marker')
                    recording = True
                    deadline = self.clock() + 31
                    self._emit(token,'recording',culture)
                elif line.startswith('TEXT ') and stopping:
                    text = base64.b64decode(line[5:],validate=True).decode('utf-8')
                    if len(text) > MAX_TEXT or any(ord(ch) < 32 and ch not in '\n\t\r' for ch in text):
                        raise ValueError('Invalid transcript')
                    self._emit(token,'transcript',text.strip())
                    return
                elif line == 'STOPPED' and stopping:
                    self._emit(token,'stopped')
                elif line.startswith('ERROR ') and line[6:] in ERRORS:
                    self._emit(token,'error',line[6:])
                    return
                elif not raw:
                    self._emit(token,'error','engine')
                    return
                else:
                    raise ValueError('Unexpected speech response')
        except (OSError, ValueError, UnicodeError, subprocess.SubprocessError):
            if not cancelled.is_set():
                self._emit(token,'error','protocol' if process is not None else 'engine')
        finally:
            if process is not None:
                try:
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=1)
                except (OSError, subprocess.TimeoutExpired):
                    pass
                for stream in (process.stdin,process.stdout):
                    if stream:
                        stream.close()
            if reader:
                reader.join(timeout=.3)
            with self.lock:
                if self.process is process:
                    self.process = None

    def close(self):
        self.cancel()
