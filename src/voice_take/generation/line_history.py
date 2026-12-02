"""Compare immutable line audio and assemble restores without speech synthesis."""
from copy import deepcopy
import hashlib
import wave
from uuid import uuid4

from voice_take.generation.checkpoints import digest, generation_scene_fields, read_valid_checkpoint, save_line_checkpoint
from voice_take.services.speech import export_take

FRAME_FIELDS = ('leading_frames', 'spoken_frames', 'trailing_frames')


def sample_rate(store, take):
    if take.get('sample_rate'):
        return take['sample_rate']
    with wave.open(str(store.root / take['id'] / 'narration.wav'), 'rb') as audio:
        return audio.getframerate()


def ancestors(store, take):
    """A full generation starts a new lineage; retakes preserve line positions."""
    seen = set()
    while take:
        if take['id'] in seen:
            raise ValueError('This take history contains a cycle.')
        seen.add(take['id'])
        yield take
        parent_id = take.get('recovery', {}).get('earlier_id')
        parent = store.get(parent_id) if parent_id else None
        if parent and (len(parent['scenes']) != len(take['scenes']) or any(
            parent.get(key) != take.get(key)
            for key in ('project_id', 'provider', 'voice_id', 'language', 'segment_gap_ms')
        )):
            raise ValueError('These takes do not share a compatible line history.')
        take = parent


def read_line(store, take, index):
    folder = store.root / take['id']
    checkpoint = take.get('recovery', {}).get('lines', {}).get(str(index))
    if checkpoint:
        clip = read_valid_checkpoint(folder, index, checkpoint, checkpoint.get('line_fingerprint'))
        if clip is None:
            raise ValueError('Saved line audio is missing or corrupt.')
    else:
        clip = (folder / f'{index}.pcm').read_bytes()
        if not clip or len(clip) % 2:
            raise ValueError('Saved line audio is empty or incomplete.')
    scene = take['scenes'][index]
    if any(not isinstance(scene.get(key), int) or scene[key] < 0 for key in FRAME_FIELDS):
        raise ValueError('This older line has no reliable timing metadata.')
    frames = sum(scene[key] for key in FRAME_FIELDS)
    if scene['spoken_frames'] <= 0 or frames * 2 > len(clip):
        raise ValueError('Saved line timing does not match its audio.')
    if checkpoint and any(checkpoint['frames'][key] != scene[key] for key in FRAME_FIELDS):
        raise ValueError('Saved line timing changed after generation.')
    return clip


def line_versions(store, take, index):
    versions = []
    seen = set()
    for candidate in ancestors(store, take):
        if candidate['status'] != 'ready':
            continue
        scene = candidate['scenes'][index]
        try:
            clip = read_line(store, candidate, index)
            # Fixed-timing padding is not part of the individual segment export.
            clip = clip[:2 * sum(scene[key] for key in FRAME_FIELDS)]
            identity = digest([generation_scene_fields(scene), hashlib.sha256(clip).hexdigest()])
            if identity in seen:
                continue
            seen.add(identity)
            duration = len(clip) / (2 * sample_rate(store, candidate))
            error = None
        except (OSError, ValueError, wave.Error) as failure:
            duration, error = None, str(failure) if isinstance(failure, ValueError) else 'Saved audio is unavailable.'
        versions.append(dict(take_id=candidate['id'], scene=generation_scene_fields(scene),
                             current=candidate['id'] == take['id'], available=error is None,
                             duration=duration, error=error))
    return versions


def restore_line(store, take, source, index, keep_timing, request_id):
    signature = digest(dict(operation='restore', take=take['id'], source=source['id'],
                            index=index, keep_timing=keep_timing))
    matching = store.matching_job(signature, request_id)
    if matching:
        return matching
    if source['id'] == take['id']:
        raise ValueError('This line version is already selected.')
    if not any(item['id'] == source['id'] for item in ancestors(store, take)):
        raise ValueError('Choose a version from this take’s own line history.')
    rate = sample_rate(store, take)
    if rate != sample_rate(store, source):
        raise ValueError('These versions use different audio sample rates.')
    clips = [read_line(store, take, position) if position != index else b''
             for position in range(len(take['scenes']))]
    replacement = read_line(store, source, index)
    source_scene = source['scenes'][index]
    replacement = replacement[:2 * sum(source_scene[key] for key in FRAME_FIELDS)]
    if keep_timing:
        remaining = len(read_line(store, take, index)) - len(replacement)
        if remaining < 0:
            raise ValueError('This version is longer than the current line. Turn off fixed timing to restore it.')
        replacement += bytes(remaining)
    clips[index] = replacement
    restored = deepcopy(take)
    restored.update(id=uuid4().hex, sample_rate=rate, status='ready')
    restored.pop('error', None)
    restored['scenes'][index] = deepcopy(source_scene)
    if sum(len(scene['text']) for scene in restored['scenes']) > 20000:
        raise ValueError('Restoring this text would exceed the 20000-character script limit.')
    restored['line_restore'] = dict(source_take_id=source['id'], index=index)
    restored['progress'] = dict(stage='complete', completed=1, total=1, current_line=None, operation='retake')
    restored['recovery'] = dict(version=1, aliases=take.get('recovery', {}).get('aliases', {}),
                                engine=take.get('recovery', {}).get('engine', 'archived-audio'),
                                lines={}, signature=signature, request_id=request_id,
                                earlier_id=take['id'], index=index, keep_timing=keep_timing)
    folder = store.root / restored['id']
    folder.mkdir(mode=0o700)
    for position, clip in enumerate(clips):
        save_line_checkpoint(folder, restored, position, clip)
    restored['duration'] = export_take(folder, restored['scenes'], clips, rate)
    # Publish only after every segment and export exists. Originals stay immutable.
    store.save(restored)
    return restored
