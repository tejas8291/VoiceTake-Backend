"""Versioned, credential-free line checkpoints for the single local worker."""
import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path


def canonical_numbers(value):
    """JSON 0 and 0.0 describe the same synthesis setting."""
    if isinstance(value, dict):
        return {key: canonical_numbers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [canonical_numbers(item) for item in value]
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def digest(value):
    return hashlib.sha256(json.dumps(canonical_numbers(value), sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


@lru_cache(maxsize=32)
def file_digest(path, size, modified):
    result = hashlib.sha256()
    with open(path, 'rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def generation_engine_identity(model_directory):
    package_root = Path(__file__).resolve().parents[1]
    paths = [package_root / name for name in (
        'generation/checkpoints.py', 'api/application.py', 'schemas/requests.py',
        'services/speech.py', 'services/kokoro.py', 'services/english.py', 'audio/processing.py', 'domain/voices.py',
    )]
    paths += [model_directory / name for name in ('model_quantized.onnx', 'voices-v1.0.bin')]
    return digest([(path.name, file_digest(str(path), path.stat().st_size, path.stat().st_mtime_ns)
                    if path.is_file() else None) for path in paths])


def generation_scene_fields(scene):
    return {key: value for key, value in scene.items() if key not in
            {'leading_frames', 'spoken_frames', 'trailing_frames', 'start', 'end'}}


def line_fingerprint(take, index):
    scenes = take['scenes']
    return digest({'scene': generation_scene_fields(scenes[index]), 'before': generation_scene_fields(scenes[index - 1]) if index else None,
                   'after': generation_scene_fields(scenes[index + 1]) if index + 1 < len(scenes) else None,
                   'index': index, 'total': len(scenes), 'provider': take['provider'],
                   'voice': take['voice_id'], 'language': take['language'], 'rate': take['sample_rate'],
                   'gap': take.get('segment_gap_ms'), 'aliases': take['recovery']['aliases'],
                   'engine': take['recovery']['engine']})


def read_valid_checkpoint(folder, index, checkpoint, expected):
    if not checkpoint or checkpoint.get('line_fingerprint') != expected:
        return None
    try:
        clip = (folder / f'{index}.pcm').read_bytes()
    except OSError:
        return None
    if not clip or len(clip) % 2 or len(clip) != checkpoint.get('bytes'):
        return None
    if hashlib.sha256(clip).hexdigest() != checkpoint.get('sha256'):
        return None
    frames = checkpoint.get('frames', {})
    if any(not isinstance(frames.get(k), int) or frames[k] < 0 for k in
           ('leading_frames', 'spoken_frames', 'trailing_frames')):
        return None
    if sum(frames.values()) * 2 > len(clip):
        return None
    return clip


def save_line_checkpoint(folder, take, index, clip):
    path = folder / f'{index}.pcm'
    temporary = path.with_suffix('.pcm.tmp')
    with temporary.open('wb') as output:
        output.write(clip)
        output.flush()
        os.fsync(output.fileno())
    temporary.replace(path)
    scene = take['scenes'][index]
    take['recovery']['lines'][str(index)] = {
        'line_fingerprint': line_fingerprint(take, index), 'bytes': len(clip),
        'sha256': hashlib.sha256(clip).hexdigest(),
        'frames': {key: scene.get(key, 0) for key in ('leading_frames', 'spoken_frames', 'trailing_frames')},
    }
