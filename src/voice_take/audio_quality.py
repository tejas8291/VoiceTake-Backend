"""Read-only signal checks; these do not assess pronunciation or emotion."""
from array import array
import hashlib
import math
import sys
import wave


def inspect_take(folder, take):
    rate = take.get('sample_rate')
    if not rate:
        with wave.open(str(folder / 'narration.wav'), 'rb') as audio:
            rate = audio.getframerate()
    warnings = []
    checked = 0
    for index, scene in enumerate(take['scenes']):
        def warn(code, message, playable=True):
            warnings.append(dict(line=index + 1, code=code, message=message, playable=playable))
        try:
            pcm = (folder / f'{index}.pcm').read_bytes()
        except OSError:
            warn('missing', 'Segment file is unavailable.', False)
            continue
        checkpoint = take.get('recovery', {}).get('lines', {}).get(str(index))
        if not pcm or len(pcm) % 2 or (checkpoint and (
            len(pcm) != checkpoint.get('bytes') or hashlib.sha256(pcm).hexdigest() != checkpoint.get('sha256')
        )):
            warn('corrupt', 'Segment file is empty, incomplete or changed.', False)
            continue
        samples = array('h')
        samples.frombytes(pcm)
        if sys.byteorder != 'little':
            samples.byteswap()
        # Exclude known intentional padding, including fixed-timing retake filler.
        start = scene.get('leading_frames', 0)
        end = start + scene.get('spoken_frames', len(samples) - start)
        if start < 0 or end > len(samples) or end <= start:
            warn('corrupt', 'Segment timing does not match its audio.', False)
            continue
        speech = samples[start:end]
        checked += 1
        rms = math.sqrt(sum(value * value for value in speech) / len(speech))
        if rms < 58:  # Approximately -55 dBFS.
            warn('quiet', 'Speech is nearly silent. Listen before exporting.')
        else:
            longest = run = 0
            for value in speech:
                run = run + 1 if abs(value) < 104 else 0  # -50 dBFS
                longest = max(longest, run)
            if longest / rate >= 1.5:
                warn('silence', f'Possible long pause inside speech ({longest / rate:.1f} s). It may be intentional.')
        if sum(abs(value) >= 32760 for value in speech) >= max(3, len(speech) * 0.001):
            warn('clipping', 'Repeated samples near the digital ceiling: possible clipping.')
    return dict(total=len(take['scenes']), checked=checked, warnings=warnings)
