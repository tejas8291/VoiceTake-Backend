import hashlib
import math
import struct
import tempfile
import unittest
from pathlib import Path
from voice_take.audio.quality import inspect_take


class AudioQualityTest(unittest.TestCase):
    def check(self, clips, scenes=None, checkpoints=None):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            for index, clip in enumerate(clips):
                if clip is not None:
                    (folder / f'{index}.pcm').write_bytes(clip)
            before = {p.name: p.read_bytes() for p in folder.iterdir()}
            result = inspect_take(folder, dict(sample_rate=1000, scenes=scenes or [{} for _ in clips], recovery={'lines': checkpoints or {}}))
            self.assertEqual(before, {p.name: p.read_bytes() for p in folder.iterdir()})
            return result

    def tone(self, frames=1000):
        return b''.join(struct.pack('<h', int(3000 * math.sin(i * 0.3))) for i in range(frames))

    def test_clean_and_intentional_padding(self):
        tone = self.tone()
        result = self.check([bytes(4000) + tone + bytes(6000)], [dict(leading_frames=2000, spoken_frames=1000, trailing_frames=3000)])
        self.assertEqual(result['warnings'], [])
        self.assertEqual(result['checked'], 1)

    def test_missing_corrupt_and_quiet_line_numbers(self):
        result = self.check([None, b'x', bytes(2000)])
        self.assertEqual([(w['line'], w['code']) for w in result['warnings']], [(1, 'missing'), (2, 'corrupt'), (3, 'quiet')])
        self.assertFalse(result['warnings'][0]['playable'])

    def test_internal_silence_and_clipping(self):
        result = self.check([self.tone() + bytes(3200) + self.tone(), struct.pack('<h', 32767) * 1000])
        self.assertEqual([w['code'] for w in result['warnings']], ['silence', 'clipping'])

    def test_checkpoint_detects_changed_audio(self):
        clip = self.tone()
        checkpoint = dict(bytes=len(clip), sha256=hashlib.sha256(clip).hexdigest())
        self.assertEqual(self.check([clip], checkpoints={'0': checkpoint})['warnings'], [])
        self.assertEqual(self.check([clip[::-1]], checkpoints={'0': checkpoint})['warnings'][0]['code'], 'corrupt')

    def test_invalid_frame_metadata(self):
        self.assertEqual(self.check([self.tone()], [dict(spoken_frames=2000)])['warnings'][0]['code'], 'corrupt')

    def test_api_ready_only_and_existing_audio_unchanged(self):
        from unittest.mock import patch
        from uuid import uuid4
        from fastapi.testclient import TestClient
        from voice_take.api import application as main
        from voice_take.repositories.take_repository import Store
        with tempfile.TemporaryDirectory() as directory, patch.object(main, 'store', Store(Path(directory))), TestClient(main.app, base_url='http://127.0.0.1:8000') as client:
            identifier = uuid4().hex
            folder = Path(directory) / identifier
            folder.mkdir()
            clip = self.tone()
            (folder / '0.pcm').write_bytes(clip)
            take = dict(id=identifier, status='running', sample_rate=1000, scenes=[{'text': 'आरव।'}])
            main.store.save(take)
            self.assertEqual(client.get(f'/api/takes/{identifier}/quality').status_code, 409)
            take['status'] = 'ready'
            main.store.save(take)
            response = client.get(f'/api/takes/{identifier}/quality')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['warnings'], [])
            self.assertEqual((folder / '0.pcm').read_bytes(), clip)
            self.assertEqual(client.get(f'/api/takes/{identifier}/segments/0/wav').status_code, 200)
            (folder / '0.pcm').unlink()
            self.assertEqual(client.get(f'/api/takes/{identifier}/quality').json()['warnings'][0]['code'], 'missing')
