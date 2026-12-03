"""Process protocol failures must not affect the installed Kokoro runtime."""
import json
from pathlib import Path
from queue import Empty
import sys
import tempfile
import unittest
from unittest.mock import patch

from voice_take.voice_cloning import engine as module

WORKER = '''
import json, sys, wave
for line in sys.stdin:
    request = json.loads(line)
    with wave.open(request['output'], 'wb') as audio:
        audio.setparams((1,2,48000,0,'NONE','not compressed'))
        audio.writeframes(b'\\x20\\x00'*4800)
    print('VOICETAKE_CLONE:'+json.dumps({'ok':True,'sample_rate':48000}),flush=True)
'''


class CloneWorkerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.engine = module.LocalCloneEngine(self.root)
        self.engine.python = Path(sys.executable)
        self.engine.model = self.root/'model'
        self.engine.model.mkdir()
        for name in ('config.json','audiovae.pth','model.safetensors'):
            (self.engine.model/name).write_text('{}')
        self.addCleanup(self.engine.close)
        self.fake_file = self.root/'engine.py'
        (self.root/'service.py').write_text('test service')
        self.worker = self.root/'worker.py'
        self.worker.write_text(WORKER)

    def test_persistent_process_runs_two_requests_and_closes(self):
        with patch.object(module, '__file__', str(self.fake_file)):
            pcm,rate = self.engine.generate('A first line.',self.root/'reference.wav',self.root/'one.wav')
            first_process = self.engine.process
            self.engine.generate('A second line.',self.root/'reference.wav',self.root/'two.wav')
            self.assertIs(first_process,self.engine.process)
            self.assertEqual((len(pcm),rate),(9600,48000))
            self.engine.close()
            self.assertIsNotNone(first_process.poll())

    def test_worker_crash_returns_actionable_error(self):
        self.worker.write_text('raise SystemExit(19)\n')
        with patch.object(module,'__file__',str(self.fake_file)):
            with self.assertRaisesRegex(ValueError,'worker stopped'):
                self.engine.generate('A line.',self.root/'reference.wav',self.root/'out.wav')
        self.assertIsNone(self.engine.process)

    def test_timeout_terminates_worker_and_allows_clean_retry(self):
        self.worker.write_text('import time\ntime.sleep(600)\n')
        with patch.object(module,'__file__',str(self.fake_file)):
            original_start = self.engine._start
            def start_without_reply():
                original_start()
                self.engine.responses.get = lambda **_: (_ for _ in ()).throw(Empty())
            with patch.object(self.engine,'_start',side_effect=start_without_reply):
                with self.assertRaisesRegex(ValueError,'timed out'):
                    self.engine.generate('A line.',self.root/'reference.wav',self.root/'out.wav')
            self.assertIsNone(self.engine.process)
            self.worker.write_text(WORKER)
            pcm,_ = self.engine.generate('Retry line.',self.root/'reference.wav',self.root/'retry.wav')
            self.assertTrue(pcm)

    def test_model_contents_change_identity_and_missing_setup_never_falls_back(self):
        with patch.object(module,'__file__',str(self.fake_file)):
            self.fake_file.write_text('adapter')
            before=self.engine.identity()
            (self.engine.model/'audiovae.pth').write_text('changed weights')
            self.assertNotEqual(before,self.engine.identity())
        self.engine.enabled=False
        with self.assertRaisesRegex(ValueError,'not installed'):
            self.engine.generate('A line.',self.root/'reference.wav',self.root/'out.wav')

    def test_real_worker_exits_when_parent_pipe_closes_during_inference(self):
        import os
        import subprocess
        import time
        stubs = self.root/'stubs'
        stubs.mkdir()
        (stubs/'torch.py').write_text('def set_num_threads(value): pass\n')
        (stubs/'numpy.py').write_text('')
        (stubs/'soundfile.py').write_text('')
        marker = self.root/'inference-started'
        (stubs/'voxcpm.py').write_text('''
import os, time
from pathlib import Path
class VoxCPM:
    @classmethod
    def from_pretrained(cls, *args, **kwargs): return cls()
    def generate(self, **kwargs):
        Path(os.environ['TEST_CLONE_MARKER']).write_text('started')
        time.sleep(600)
''')
        process = subprocess.Popen([sys.executable, str(Path(module.__file__).with_name('worker.py'))],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env={**os.environ,'PYTHONPATH':str(stubs),'VOICE_TAKE_CLONE_MODEL':'test-model','TEST_CLONE_MARKER':str(marker)})
        try:
            process.stdin.write(json.dumps({'text':'A line.','reference':'test.wav','output':'out.wav'})+'\n')
            process.stdin.flush()
            deadline=time.monotonic()+5
            while not marker.exists() and process.poll() is None and time.monotonic()<deadline:
                time.sleep(0.02)
            self.assertTrue(marker.exists(), 'Stub inference did not start')
            process.stdin.close()
            self.assertEqual(process.wait(timeout=3),0)
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=3)
            for handle in (process.stdout,process.stderr):
                handle.close()

    def test_virtualenv_executable_symlink_is_preserved(self):
        executable=self.root/'venv-python'
        try:
            executable.symlink_to(sys.executable)
        except OSError:
            self.skipTest('Creating symlinks is unavailable on this platform')
        with patch.dict('os.environ',{'VOICE_TAKE_CLONE_PYTHON':str(executable)}):
            configured=module.LocalCloneEngine(self.root)
            self.assertEqual(configured.python,executable.absolute())
            self.assertNotEqual(configured.python,executable.resolve())
            configured.close()
