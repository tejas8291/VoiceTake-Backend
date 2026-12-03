"""Reference → real preview → explicit approval; immutable profiles for narration."""
from functools import lru_cache
import hashlib
from pathlib import Path
import tempfile
from time import monotonic
from uuid import uuid4
import wave

from voice_take.audio.processing import prepare_pcm
from voice_take.generation.checkpoints import digest
from voice_take.voice_cloning.engine import LocalCloneEngine
from voice_take.voice_cloning.reference_audio import decode_recording, write_wav
from voice_take.voice_cloning.repository import VoiceProfileRepository

CLONE_PREFIX = 'local_'
CLONE_SAMPLE_RATE = 48000


class VoiceCloningService:
    def __init__(self, root: Path):
        self.repository = VoiceProfileRepository(root)
        self.engine = LocalCloneEngine(root)
        # A new API process cannot still own an old synchronous preview request.
        for profile in self.repository.list():
            if profile['state'] == 'previewing':
                profile.update(state='draft', error='Preview was interrupted. Retry to generate a new comparison.')
                self.repository.save(profile)

    def public(self, profile: dict) -> dict:
        return {key: profile[key] for key in ('id', 'name', 'language', 'state', 'quality', 'preview', 'created_at', 'error')}

    def create(self, name: str, language: str, data: bytes, extension: str) -> dict:
        pcm, quality, excerpt = decode_recording(data, extension)
        profile = self.repository.create(name, language, quality)
        folder = self.repository.folder(profile['id'])
        try:
            write_wav(folder / 'recording.wav', pcm)
            write_wav(folder / 'reference.wav', excerpt)
            profile['reference_sha256'] = hashlib.sha256(excerpt).hexdigest()
            self.repository.save(profile)
        except Exception:
            self.repository.delete(profile['id'])
            raise
        return self.public(profile)

    def preview(self, profile_id: str, text: str, language: str) -> dict:
        profile = self.repository.read(profile_id)
        identity = self.identity(profile)
        profile.update(state='previewing', error=None)
        self.repository.save(profile)
        folder = self.repository.folder(profile_id)
        started = monotonic()
        try:
            pcm, rate = self.engine.generate(text, folder / 'reference.wav', folder / 'preview.wav')
            # Engine writes a validated WAV; keep the exact preview and its revision together.
            profile.update(state='previewed', preview={'id': uuid4().hex, 'text': text, 'language': language,
                'duration': round(len(pcm) / (rate*2), 3), 'generation_seconds': round(monotonic()-started, 2),
                'engine': 'VoxCPM2', 'sample_rate': rate}, preview_engine=identity,
                preview_sha256=hashlib.sha256((folder / 'preview.wav').read_bytes()).hexdigest())
            self.repository.save(profile)
        except Exception as error:
            profile.update(state='draft', error=str(error) if isinstance(error, ValueError) else 'Preview failed. Retry when the local engine is ready.')
            self.repository.save(profile)
            raise ValueError(profile['error']) from None
        return self.public(profile)

    def approve(self, profile_id: str, preview_id: str) -> dict:
        profile = self.repository.read(profile_id)
        if profile['state'] not in ('previewed', 'ready') or not profile['preview'] or profile['preview']['id'] != preview_id:
            raise ValueError('Generate and listen to the current preview before saving this voice.')
        if profile.get('preview_engine') != self.identity(profile):
            raise ValueError('The model or reference changed. Generate a new preview before saving.')
        try:
            preview = (self.repository.folder(profile_id) / 'preview.wav').read_bytes()
        except OSError:
            raise ValueError('The preview file is missing. Generate a new preview.') from None
        if hashlib.sha256(preview).hexdigest() != profile.get('preview_sha256'):
            raise ValueError('The preview file changed. Generate a new preview.')
        profile.update(state='ready')
        self.repository.save(profile)
        return self.public(profile)

    def ready_profile(self, voice_id: str) -> dict:
        if not voice_id.startswith(CLONE_PREFIX):
            raise ValueError('Choose a saved local voice profile.')
        profile = self.repository.read(voice_id[len(CLONE_PREFIX):])
        if profile['state'] != 'ready':
            raise ValueError('Listen to the generated preview and save this voice before using it.')
        if profile.get('preview_engine') != self.identity(profile):
            raise ValueError('The local model changed. Compare a new preview and save this voice again.')
        return profile

    def identity(self, profile: dict) -> str:
        folder = self.repository.folder(profile['id'])
        try:
            with wave.open(str(folder / 'reference.wav'), 'rb') as audio:
                if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, 16000):
                    raise ValueError('The voice reference format changed. Record a new profile.')
                pcm = audio.readframes(audio.getnframes())
        except (OSError, wave.Error, EOFError):
            raise ValueError('The voice reference is missing or damaged. Record a new profile.') from None
        if hashlib.sha256(pcm).hexdigest() != profile['reference_sha256']:
            raise ValueError('The voice reference changed. Record a new profile.')
        return digest({'engine': self.engine.identity(), 'reference': profile['reference_sha256']})

    def generate(self, text: str, voice_id: str) -> bytes:
        profile = self.ready_profile(voice_id)
        reference = self.repository.folder(profile['id']) / 'reference.wav'
        with tempfile.TemporaryDirectory(prefix='clone-line-', dir=self.repository.root) as folder:
            pcm, rate = self.engine.generate(text, reference, Path(folder) / 'line.wav')
        return prepare_pcm(pcm, rate, CLONE_SAMPLE_RATE, 'normal')

    def catalog(self) -> list[dict]:
        return [{'id': CLONE_PREFIX+p['id'], 'name': p['name'], 'age': '', 'sound': 'My voice · Experimental',
                 'languages': ['hi','en','hinglish'], 'preview_url': f"/api/local-voices/{p['id']}/files/preview.wav"}
                for p in self.repository.list() if p['state'] == 'ready']


@lru_cache(maxsize=8)
def voice_cloning_service(root: Path) -> VoiceCloningService:
    return VoiceCloningService(root)
