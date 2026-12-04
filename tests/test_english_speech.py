"""English neural routing must not alter Hindi or the legacy fallback format."""
from array import array
import unittest
from unittest.mock import Mock, patch
from voice_take.services.speech import DemoSpeech
from voice_take.services import english


class EnglishSpeechTest(unittest.TestCase):
    def test_english_uses_installed_model_and_keeps_provider_sample_rate(self):
        with patch('voice_take.services.speech.english_voice_available', return_value=True), \
             patch('voice_take.services.speech.synthesize_english', return_value=b'\x08\x00' * 2400) as synth, \
             patch('voice_take.services.speech.prepare_pcm', return_value=b'\x08\x00' * 2205) as convert, \
             patch('voice_take.services.speech.subprocess.run') as process:
            pcm = DemoSpeech().generate('A comfortable sentence.', 'warm', 'adult-neutral', '', '', 'en')
        synth.assert_called_once_with('A comfortable sentence.', 'warm', 'adult-neutral', has_next_line=False)
        convert.assert_called_once_with(b'\x08\x00' * 2400, 24000, 22050, 'normal')
        process.assert_not_called()
        self.assertEqual(len(pcm), 4410)

    def test_hindi_still_calls_the_existing_adapter_unchanged(self):
        with patch('voice_take.services.speech.synthesize_hindi', return_value=b'\x08\x00') as hindi, \
             patch('voice_take.services.speech.synthesize_english') as en:
            result = DemoSpeech().generate('आरव ने दरवाज़ा खोला।', 'storytelling', 'hindi-natural-male', '', 'अगली पंक्ति।', 'hi')
        self.assertEqual(result, b'\x08\x00')
        hindi.assert_called_once_with('आरव ने दरवाज़ा खोला।', 'storytelling', has_next_line=True, speaker='hm_omega')
        en.assert_not_called()

    def test_available_only_for_installed_english_speakers(self):
        with patch.object(english, 'model_supports_voice', return_value=True) as supported:
            self.assertTrue(english.english_voice_available('adult-neutral'))
            self.assertFalse(english.english_voice_available('unknown-voice'))
        supported.assert_called_once_with('am_michael')
        with patch.object(english, 'model_supports_voice', return_value=False):
            self.assertFalse(english.english_voice_available('adult-neutral'))

    def test_neural_output_is_finite_bounded_and_preserves_paragraph(self):
        model = Mock()
        model.create.return_value = ([-.5, 0., .5], 24000)
        text = 'Hello, this is my own voice. I take a short breath, and then finish my thought.'
        with patch.object(english, 'get_kokoro_model', return_value=model):
            pcm = english.synthesize_english(text, 'conversational', 'adult-neutral', has_next_line=False)
        args = model.create.call_args
        self.assertEqual(args.args[0], text)
        self.assertEqual(args.kwargs['voice'], 'am_michael')
        self.assertEqual(args.kwargs['lang'], 'en-us')
        self.assertFalse(args.kwargs['trim'])
        self.assertGreaterEqual(args.kwargs['speed'], .85)
        self.assertLessEqual(args.kwargs['speed'], .96)
        self.assertEqual(len(pcm), 6)
        self.assertLess(max(abs(n) for n in array('h', pcm)), 32767)
        for samples, rate in [([],24000),([float('nan')],24000),([0.]*4,24000),([1.]*4,22050)]:
            model.create.return_value = (samples, rate)
            with patch.object(english, 'get_kokoro_model', return_value=model), self.assertRaises(ValueError):
                english.synthesize_english('A sentence.', 'warm', 'adult-neutral', has_next_line=False)

    def test_following_line_gets_short_boundary_pause_only(self):
        model = Mock()
        model.create.return_value = ([.2]*240, 24000)
        with patch.object(english, 'get_kokoro_model', return_value=model):
            single = english.synthesize_english('A sentence.', 'warm', 'adult-neutral', has_next_line=False)
            followed = english.synthesize_english('A sentence.', 'warm', 'adult-neutral', has_next_line=True)
        self.assertTrue(followed.startswith(single))
        added = (len(followed)-len(single))/48000
        self.assertGreaterEqual(added,.15)
        self.assertLessEqual(added,.3)

    def test_childlike_and_older_presets_use_distinct_installed_neural_voices(self):
        voices = ['young-bright', 'senior-soft', 'senior-low']
        with patch.object(english, 'model_supports_voice', return_value=True):
            for voice in voices:
                self.assertTrue(english.english_voice_available(voice), voice)
        self.assertEqual(len({english.ENGLISH_SPEAKERS[voice] for voice in voices}), 3)
        for voice in voices:
            model = Mock()
            model.create.return_value = ([.2] * 240, 24000)
            with patch.object(english, 'get_kokoro_model', return_value=model):
                english.synthesize_english('Speak clearly, then take a breath.', 'warm', voice, has_next_line=False)
            self.assertGreaterEqual(model.create.call_args.kwargs['speed'], .70)
            self.assertLessEqual(model.create.call_args.kwargs['speed'], 1.)
            self.assertFalse(model.create.call_args.kwargs['trim'])

    def test_hindi_and_hinglish_legacy_presets_use_supported_hindi_speakers(self):
        for language in ['hi', 'hinglish']:
            for voice in ['young-bright', 'adult-neutral', 'adult-feminine', 'adult-masculine', 'senior-soft', 'senior-low']:
                with patch('voice_take.services.speech.model_supports_voice', return_value=True), \
                     patch('voice_take.services.speech.synthesize_hindi', return_value=b'\x08\x00' * 240) as hindi, \
                     patch('voice_take.services.speech.prepare_pcm', return_value=b'\x08\x00' * 220) as convert, \
                     patch('voice_take.services.speech.subprocess.run') as process:
                    DemoSpeech().generate('आरव ने bedroom का दरवाज़ा खोला।', 'warm', voice, '', '', language)
                self.assertIn(hindi.call_args.kwargs['speaker'], ['hm_omega', 'hm_psi', 'hf_alpha'])
                convert.assert_called_once_with(b'\x08\x00' * 240, 24000, 22050, 'normal')
                process.assert_not_called()
