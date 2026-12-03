"""A persistent optional model process; no model imports or downloads in FastAPI."""
import atexit
import json
import os
from pathlib import Path
from queue import Queue, Empty
import subprocess
from threading import Lock, Thread
import wave

from voice_take.generation.checkpoints import digest, file_digest

PROTOCOL = 'VOICETAKE_CLONE:'


class LocalCloneEngine:
    def __init__(self, runtime_root: Path):
        self.root = runtime_root
        default_python = Path.cwd() / '.runtime/voice-clone-venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        # Preserve the venv executable path: resolving its symlink bypasses pyvenv.cfg.
        self.python = Path(os.getenv('VOICE_TAKE_CLONE_PYTHON') or default_python).expanduser().absolute()
        self.model = Path(os.getenv('VOICE_TAKE_CLONE_MODEL') or runtime_root / 'models/voxcpm2').expanduser().resolve()
        self.enabled = os.getenv('VOICE_TAKE_LOCAL_CLONING', '1') == '1'
        self.process = None
        self.responses = Queue()
        self.lock = Lock()
        self.log = None
        atexit.register(self.close)

    def status(self) -> dict:
        configured = self.enabled and self.python.is_file() and all((self.model / name).is_file() for name in ('config.json', 'model.safetensors', 'audiovae.pth'))
        return {'enabled': self.enabled, 'configured': configured, 'engine': 'VoxCPM2',
                'message': ('Ready for an experimental generated preview. First use loads the model.' if configured else
                    'Local cloning is not set up on this computer yet. Recordings can be saved, but generated previews need the optional model setup.')}

    def identity(self) -> str:
        if not self.status()['configured']:
            raise ValueError('Set up the optional local cloning model before generating a preview.')
        # Include model contents and adapter source so old checkpoints cannot cross model versions.
        paths = sorted(p for p in self.model.rglob('*') if p.is_file() and p.suffix in {'.json', '.bin', '.safetensors', '.model', '.pth', '.py'})
        paths += [Path(__file__), Path(__file__).with_name('worker.py'),
                  Path(__file__).with_name('service.py')]
        return digest([(str(p.relative_to(self.model)) if p.is_relative_to(self.model) else p.name,
                        file_digest(str(p), p.stat().st_size, p.stat().st_mtime_ns)) for p in paths])

    def close(self):
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=5)
            for handle in (self.process.stdin, self.process.stdout):
                if handle:
                    handle.close()
            self.process = None
        if self.log:
            self.log.close()
            self.log = None

    def _start(self):
        if self.process is not None and self.process.poll() is None:
            return
        self.close()
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        log_path = self.root / 'voice-clone-worker.log'
        self.log = log_path.open('a', encoding='utf-8')
        log_path.chmod(0o600)
        environment = {**os.environ, 'VOICE_TAKE_CLONE_MODEL': str(self.model),
                       'HF_HUB_OFFLINE': '1', 'HF_HUB_DISABLE_IMPLICIT_TOKEN': '1',
                       'HF_HOME': str(self.root / 'voice-clone-cache'), 'TRANSFORMERS_OFFLINE': '1', 'PYTHONUTF8': '1'}
        self.process = subprocess.Popen([str(self.python), '-u', str(Path(__file__).with_name('worker.py'))],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log,
            text=True, encoding='utf-8', env=environment)
        self.responses = Queue()
        process, replies = self.process, self.responses

        def read_replies():
            try:
                for line in process.stdout:
                    if line.startswith(PROTOCOL):
                        replies.put(json.loads(line[len(PROTOCOL):]))
            except (OSError, ValueError):
                pass
            finally:
                replies.put({'ok': False, 'error': 'The local voice worker stopped. Retry the preview.'})
        Thread(target=read_replies, daemon=True).start()

    def generate(self, text: str, reference: Path, output: Path) -> tuple[bytes, int]:
        if not self.status()['configured']:
            raise ValueError('The local cloning model is not installed. Existing Kokoro voices still work.')
        with self.lock:
            try:
                self._start()
                self.process.stdin.write(json.dumps({'text': text, 'reference': str(reference), 'output': str(output)}, ensure_ascii=False) + '\n')
                self.process.stdin.flush()
                reply = self.responses.get(timeout=600)
                if not reply.get('ok'):
                    self.close()
                    raise ValueError(reply.get('error', 'Local voice generation failed.'))
                with wave.open(str(output), 'rb') as audio:
                    rate = audio.getframerate()
                    if audio.getnchannels() != 1 or audio.getsampwidth() != 2 or rate not in (24000, 44100, 48000):
                        raise ValueError('The model returned an unsupported audio format.')
                    pcm = audio.readframes(audio.getnframes())
                if not pcm or len(pcm) % 2 or len(pcm) > rate * 180 * 2:
                    raise ValueError('The model returned invalid audio.')
                return pcm, rate
            except Empty:
                self.close()
                raise ValueError('Local generation timed out. Try a shorter preview or review the hardware requirements.') from None
            except (OSError, subprocess.SubprocessError, wave.Error, EOFError):
                self.close()
                raise ValueError('The local voice worker could not start. Check the optional model setup.') from None
