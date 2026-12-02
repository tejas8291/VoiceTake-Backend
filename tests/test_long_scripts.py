import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from pydantic import ValidationError
from fastapi.testclient import TestClient
from voice_take.api import application as main
from voice_take.repositories.take_repository import Store
from voice_take.services.speech import DemoSpeech


class LongScriptTest(unittest.TestCase):
    def test_request_boundaries(self):
        main.Generation(scenes=[{'text': 'क' * 100}] * 200)
        for scenes in [[{'text': 'क'}] * 201, [{'text': 'क' * 100}] * 199 + [{'text': 'क' * 101}]]:
            with self.assertRaises(ValidationError):
                main.Generation(scenes=scenes)
        main.Retake(index=199, scene={'text': 'अंत।'})
        with self.assertRaises(ValidationError):
            main.Retake(index=200, scene={'text': 'अंत।'})

    def test_thirty_lines_export_and_last_line_retake(self):
        scenes = [{'text': f'लाइन {i + 1}। आरव ने दरवाज़ा खोला। ' + ('वह धीरे आगे बढ़ा। ' * 3).strip()} for i in range(30)]
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(main, 'store', Store(Path(folder))),
              patch.object(main, 'mode', 'demo'), patch.object(main, 'provider', DemoSpeech()),
              patch.object(main, 'neural_voice_supported', return_value=True),
              patch('voice_take.services.speech.synthesize_hindi', return_value=b'\x08\x00' * 2400) as synth,
              TestClient(main.app, base_url='http://127.0.0.1:8000', headers={'Origin': 'http://127.0.0.1:5173'}) as client):
            response = client.post('/api/takes', json={'language': 'hi', 'voice_id': 'hindi-natural-male', 'scenes': scenes})
            self.assertEqual(response.status_code, 202, response.text)
            take = client.get('/api/takes/' + response.json()['id']).json()
            self.assertEqual(take['status'], 'ready', take)
            self.assertEqual([s['text'] for s in take['scenes']], [s['text'] for s in scenes])
            self.assertEqual(take['progress']['completed'], 30)
            for filename in ['narration.wav', 'narration.mp3', 'captions.srt']:
                exported = client.get(f"/api/takes/{take['id']}/files/{filename}?download=true")
                self.assertEqual(exported.status_code, 200)
                self.assertTrue(exported.content)
                if filename.endswith('.srt'):
                    self.assertEqual(exported.text.count(' --> '), 30)
                    self.assertIn(scenes[-1]['text'], exported.text)
            synth.reset_mock()
            retake = client.post(f"/api/takes/{take['id']}/retakes", json={'index': 29, 'scene': {'text': 'कहानी का अंत।'}, 'keep_timing': False})
            self.assertEqual(retake.status_code, 202, retake.text)
            revised = client.get('/api/takes/' + retake.json()['id']).json()
            self.assertEqual(revised['status'], 'ready', revised)
            self.assertEqual(len(revised['scenes']), 30)
            self.assertEqual(revised['scenes'][-1]['text'], 'कहानी का अंत।')
            synth.assert_called_once()
