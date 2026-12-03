"""Private, atomic profile manifests; reference audio is never a Git asset."""
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4


class VoiceProfileRepository:
    def __init__(self, root: Path):
        self.root = root / 'voice-profiles'

    def folder(self, profile_id: str) -> Path:
        return self.root / UUID(profile_id).hex

    def read(self, profile_id: str) -> dict:
        try:
            profile = json.loads((self.folder(profile_id) / 'profile.json').read_text())
        except (OSError, ValueError):
            raise ValueError('This voice profile is unavailable. Record a new sample.') from None
        required = {'id', 'name', 'language', 'created_at', 'state', 'quality', 'preview', 'error'}
        if (not isinstance(profile, dict) or not required.issubset(profile)
                or profile['id'] != UUID(profile_id).hex
                or profile['state'] not in {'draft', 'previewing', 'previewed', 'ready'}
                or not isinstance(profile['quality'], dict)):
            raise ValueError('This voice profile is damaged. Record a new sample.')
        return profile

    def list(self) -> list[dict]:
        profiles = []
        if self.root.is_dir():
            for path in self.root.glob('*/profile.json'):
                try:
                    profiles.append(self.read(path.parent.name))
                except ValueError:
                    continue
        return sorted(profiles, key=lambda item: item['created_at'], reverse=True)

    def create(self, name: str, language: str, quality: dict) -> dict:
        profile = {'id': uuid4().hex, 'name': name, 'language': language,
                   'created_at': datetime.now(timezone.utc).isoformat(),
                   'state': 'draft', 'quality': quality, 'preview': None, 'error': None}
        self.save(profile)
        return profile

    def save(self, profile: dict):
        folder = self.folder(profile['id'])
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        temporary = folder / 'profile.json.tmp'
        with temporary.open('w', encoding='utf-8') as output:
            os.chmod(temporary, 0o600)
            json.dump(profile, output, ensure_ascii=False)
            output.flush()
            os.fsync(output.fileno())
        temporary.replace(folder / 'profile.json')

    def delete(self, profile_id: str):
        self.read(profile_id)
        shutil.rmtree(self.folder(profile_id))
