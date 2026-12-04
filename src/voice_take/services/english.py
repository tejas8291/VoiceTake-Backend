"""English narration using voices already present in the local Kokoro pack."""
from array import array
from math import isfinite
from sys import byteorder
from unicodedata import normalize

from voice_take.services.kokoro import NEURAL_SAMPLE_RATE, get_kokoro_model, model_supports_voice

# Preserve existing UI identifiers; the optional model needs no new download.
ENGLISH_SPEAKERS = {
    'young-bright': 'af_sky',
    'senior-soft': 'af_sarah',
    'senior-low': 'am_santa',
    'adult-neutral': 'am_michael',
    'adult-feminine': 'af_heart',
    'adult-masculine': 'am_adam',
}

# Model pacing, not global audio stretching or pitch changes.
ENGLISH_PACING = {
    'conversational': .88, 'curious': .88, 'warm': .88,
    'storytelling': .88, 'suspenseful': .86, 'energetic': .98,
    'warning': .96, 'reveal': .86, 'horror': .86, 'sad': .88,
    'happy': .96, 'angry': .96,
}


# Voices have different inherent speaking rates; calibrate without changing pitch.
VOICE_PACING = {
    'adult-neutral': 1.0, 'adult-feminine': .94, 'adult-masculine': .88,
    'young-bright': .84, 'senior-soft': .91, 'senior-low': .84,
}


def english_voice_available(voice_id: str | None) -> bool:
    speaker = ENGLISH_SPEAKERS.get(voice_id)
    return bool(speaker and model_supports_voice(speaker))


def synthesize_english(text: str, style: str, voice_id: str, *, has_next_line: bool) -> bytes:
    """Return clean native-rate PCM, retaining punctuation and in-sentence pauses."""
    speaker = ENGLISH_SPEAKERS[voice_id]
    spoken = ' '.join(normalize('NFC', text).split())
    if not spoken:
        raise ValueError('Enter some English text before generating.')
    samples, rate = get_kokoro_model().create(
        spoken, voice=speaker, lang='en-us', speed=ENGLISH_PACING.get(style, .88) * VOICE_PACING[voice_id],
        trim=False,
    )
    if rate != NEURAL_SAMPLE_RATE or not len(samples) or not all(isfinite(value) for value in samples):
        raise ValueError('Kokoro returned invalid English narration. Try this line again.')
    peak = max(abs(float(value)) for value in samples)
    if peak <= .0001:
        raise ValueError('Kokoro returned silent English narration. Try this line again.')
    gain = min(1., .85 / peak)
    pcm = array('h', (round(float(value) * gain * 32767) for value in samples))
    if byteorder != 'little':
        pcm.byteswap()
    result = pcm.tobytes()
    if has_next_line:
        result += bytes(2 * round(NEURAL_SAMPLE_RATE * .20))
    return result
