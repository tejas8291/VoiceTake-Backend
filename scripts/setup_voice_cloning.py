"""Install the optional runtime without changing the core API/Kokoro environment."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import venv

MODEL_REVISION = '7936080b41163874f38610f46f438e2c0757f9fd'
MODEL_FILES = ['audiovae.pth', 'config.json', 'model.safetensors', 'special_tokens_map.json',
               'tokenization_voxcpm2.py', 'tokenizer.json', 'tokenizer_config.json']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--download-model', action='store_true', help='Download the pinned official VoxCPM2 weights (several GB).')
    arguments = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    environment = root / '.runtime/voice-clone-venv'
    python = environment / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')
    if not python.exists():
        venv.EnvBuilder(with_pip=True).create(environment)
    subprocess.run([str(python), '-m', 'pip', 'install', '-r', str(root/'requirements-voice-clone.txt')], check=True)
    subprocess.run([str(python), '-m', 'pip', 'check'], check=True)
    if arguments.download_model:
        model = root / '.voice-take/models/voxcpm2'
        command = ('from huggingface_hub import snapshot_download; '
                   'snapshot_download(repo_id="openbmb/VoxCPM2", token=False, revision='+repr(MODEL_REVISION)+
                   ', local_dir='+repr(str(model))+', allow_patterns='+repr(MODEL_FILES)+')')
        subprocess.run([str(python), '-c', command], check=True, env={**os.environ,
            'HF_HOME': str(root/'.runtime/voice-clone-cache'), 'HF_HUB_DISABLE_XET':'1',
            'HF_HUB_DISABLE_IMPLICIT_TOKEN':'1'})
        (model/'voicetake-model-revision.json').write_text(json.dumps({'repository':'openbmb/VoxCPM2','revision':MODEL_REVISION}))
    print('Optional runtime ready. Restart the API after model download. Kokoro settings were not changed.')


if __name__ == '__main__':
    main()
