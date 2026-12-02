"""Character IDs are optional metadata; voice restrictions stay authoritative."""
from contextlib import ExitStack
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import ValidationError
from voice_take.api import application as main
from voice_take.services.speech import DemoSpeech
from voice_take.repositories.take_repository import Store


class CharacterProfileTest(unittest.TestCase):
    def test_optional_character_id_validation(self):
        self.assertIsNone(main.Scene(text='नमस्ते।').character_id)
        identifier = str(uuid4())
        self.assertEqual(main.Scene(text='नमस्ते।', character_id=identifier).character_id, identifier)
        for invalid in ['', 'not-a-character', identifier + '\n', 'x' * 200]:
            with self.assertRaises(ValidationError):
                main.Scene(text='नमस्ते।', character_id=invalid)

    def test_generation_retake_restore_and_export_preserve_identity(self):
        with ExitStack() as stack:
            folder = stack.enter_context(tempfile.TemporaryDirectory())
            stack.enter_context(patch.object(main, 'store', Store(Path(folder))))
            stack.enter_context(patch.object(main, 'provider', DemoSpeech()))
            stack.enter_context(patch.object(main, 'mode', 'demo'))
            stack.enter_context(patch.object(main, 'neural_voice_supported', return_value=True))
            stack.enter_context(patch.object(main, 'neural_available', return_value=True))

            def render(take, position, *_):
                take['scenes'][position].update(leading_frames=0, spoken_frames=2400, trailing_frames=0)
                return struct.pack('<h', 1000 + position) * 2400

            stack.enter_context(patch.object(main, 'render_segment', side_effect=render))
            client = stack.enter_context(TestClient(main.app, base_url='http://127.0.0.1:8000', headers={'Origin': 'http://127.0.0.1:5173'}))
            character_id = str(uuid4())
            first = {'text': 'आरव ने पूछा।', 'character_id': character_id,
                     'speaker': 'hindi-natural-male-psi', 'kind': 'dialogue'}
            response = client.post('/api/takes', json={'language': 'hi', 'voice_id': 'hindi-natural-male',
                'project_id': str(uuid4()), 'scenes': [first, {'text': 'कहानी आगे बढ़ी।'}]})
            self.assertEqual(response.status_code, 202, response.text)
            original = client.get('/api/takes/' + response.json()['id']).json()
            self.assertEqual(original['status'], 'ready')
            self.assertEqual(original['scenes'][0]['character_id'], character_id)
            self.assertIsNone(original['scenes'][1]['character_id'])
            retake = client.post(f"/api/takes/{original['id']}/retakes", json={
                'index': 0, 'scene': {**first, 'text': 'आरव फिर बोला।'}, 'keep_timing': False})
            self.assertEqual(retake.status_code, 202, retake.text)
            newer = client.get('/api/takes/' + retake.json()['id']).json()
            self.assertEqual(newer['scenes'][0]['character_id'], character_id)
            restored = client.post(f"/api/takes/{newer['id']}/segments/0/restore", json={
                'source_take_id': original['id'], 'request_id': str(uuid4()), 'keep_timing': False})
            self.assertEqual(restored.status_code, 201, restored.text)
            result = restored.json()
            self.assertEqual(result['scenes'][0]['character_id'], character_id)
            self.assertEqual(result['scenes'][0]['speaker'], first['speaker'])
            captions = client.get(f"/api/takes/{result['id']}/files/captions.srt").text
            self.assertEqual(captions.count(' --> '), 2)
            self.assertIn(first['text'], captions)
            self.assertNotIn(character_id, captions)
