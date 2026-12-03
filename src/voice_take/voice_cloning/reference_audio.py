"""Bounded decoding and measurable recording checks, without a noise-free claim."""
from array import array
import hashlib
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

import imageio_ffmpeg

REFERENCE_RATE = 16000
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MIN_SECONDS = 30
MAX_SECONDS = 120


def write_wav(path: Path, pcm: bytes, rate: int = REFERENCE_RATE):
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        audio.writeframes(pcm)
    path.chmod(0o600)


def analyze_pcm(pcm: bytes) -> tuple[dict, bytes]:
    if not pcm or len(pcm) % 2:
        raise ValueError('The recording contains no valid audio.')
    samples = array('h', pcm)
    if sys.byteorder != 'little':
        samples.byteswap()
    duration = len(samples) / REFERENCE_RATE
    if not MIN_SECONDS <= duration <= MAX_SECONDS:
        raise ValueError('Use a recording between 30 seconds and 2 minutes.')
    rms = math.sqrt(sum(value * value for value in samples) / len(samples)) / 32768
    level = 20 * math.log10(max(rms, 1e-9))
    clipped = sum(abs(value) >= 32700 for value in samples) / len(samples)
    window = REFERENCE_RATE // 50
    energy = [math.sqrt(sum(v*v for v in samples[i:i+window]) / len(samples[i:i+window])) / 32768
              for i in range(0, len(samples), window)]
    active = [value > max(0.004, rms * 0.15) for value in energy]
    voiced_seconds = sum(active) / 50
    if level < -42 or voiced_seconds < 10:
        raise ValueError('Too little clear speech. Move closer to the microphone and record again.')
    if clipped > 0.01:
        raise ValueError('The recording is distorted or clipping. Lower the microphone level and record again.')
    width = 12 * 50
    # Choose the most continuously active excerpt, not an arbitrary first 12 seconds.
    counts = [0]
    for value in active:
        counts.append(counts[-1] + value)
    start = max(range(max(1, len(active)-width+1)), key=lambda i: counts[min(i+width,len(active))]-counts[i])
    offset = start * window
    excerpt = samples[offset:offset+12*REFERENCE_RATE]
    if sys.byteorder != 'little':
        excerpt.byteswap()
    warnings = []
    if voiced_seconds / duration < 0.55:
        warnings.append('There are long quiet sections. A more continuous recording may work better.')
    if level < -30:
        warnings.append('Your recording is quiet. Try moving a little closer to the microphone.')
    if clipped > 0.001:
        warnings.append('Some samples are near clipping. A quieter input level may improve the result.')
    quality = {'duration': round(duration, 2), 'level_dbfs': round(level, 1),
               'clipped_ratio': round(clipped, 5), 'active_seconds': round(voiced_seconds, 2),
               'reference_start': round(offset / REFERENCE_RATE, 2), 'reference_seconds': 12,
               'sha256': hashlib.sha256(pcm).hexdigest(), 'warnings': warnings}
    return quality, excerpt.tobytes()


def decode_recording(data: bytes, extension: str) -> tuple[bytes, dict, bytes]:
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise ValueError('Choose a non-empty recording under 15 MB.')
    if extension not in {'.wav', '.mp3', '.m4a', '.webm', '.ogg', '.mp4'}:
        raise ValueError('Choose WAV, MP3, M4A, WebM or OGG audio.')
    headers = {
        '.wav': data[:4] in (b'RIFF', b'RF64') and data[8:12] == b'WAVE',
        '.mp3': data[:3] == b'ID3' or (len(data) > 1 and data[0] == 255 and data[1] & 224 == 224),
        '.m4a': data[4:8] == b'ftyp', '.mp4': data[4:8] == b'ftyp',
        '.webm': data[:4] == b'\x1aE\xdf\xa3', '.ogg': data[:4] == b'OggS',
    }
    if not headers[extension]:
        raise ValueError('The file contents do not match a supported audio container.')
    with tempfile.TemporaryDirectory(prefix='voicetake-reference-') as folder:
        source = Path(folder) / ('recording' + extension)
        source.write_bytes(data)
        try:
            result = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-nostdin',
                '-protocol_whitelist', 'file,pipe', '-i', str(source), '-vn', '-t', '121',
                '-ac', '1', '-ar', str(REFERENCE_RATE), '-f', 's16le', 'pipe:1'],
                capture_output=True, check=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            raise ValueError('This file could not be decoded. Upload a standard audio recording.') from None
    quality, excerpt = analyze_pcm(result.stdout)
    return result.stdout, quality, excerpt
