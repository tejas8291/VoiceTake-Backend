"""Unsupported age labels must never synthesize a substitute adult voice."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from voice_take.api import application as main
from voice_take.repositories.take_repository import Store
from voice_take.services.speech import DemoSpeech
from voice_take.domain.voices import demo_voices

class VoiceAgeSupportTest(unittest.TestCase):
    def test_unsupported_age_presets_are_explicit_in_catalog(self):
        for voice in demo_voices():
            if voice['id'] in {'young-bright', 'senior-soft', 'senior-low'}:
                self.assertEqual(voice['languages'], [])
                self.assertIsNone(voice['preview_url'])
                self.assertIn('not available', voice['description'])

    def test_generation_and_preview_reject_age_substitution_in_all_languages(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(main, 'store', Store(Path(folder))), patch.object(main, 'mode', 'demo'), patch.object(main, 'provider', DemoSpeech()), TestClient(main.app, base_url='http://127.0.0.1:8000', headers={'Origin':'http://127.0.0.1:5173'}) as client:
            for language in ['hi', 'en', 'hinglish']:
                for voice in ['young-bright', 'senior-soft', 'senior-low']:
                    response=client.post('/api/takes', json={'voice_id':voice,'language':language,'scenes':[{'text':'A new story.'}]})
                    self.assertEqual(response.status_code,422,response.text)
                    self.assertIn('not available',response.json()['detail'])
                    self.assertEqual(client.get(f'/api/voices/{voice}/preview?language={language}').status_code,422)
                    with self.assertRaisesRegex(ValueError,'not available'):
                        DemoSpeech().generate('A story.', 'warm', voice, '', '', language)
