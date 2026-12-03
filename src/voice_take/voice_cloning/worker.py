"""Private stdio inference worker, launched only in the optional model environment."""
import contextlib
import json
import os
from pathlib import Path
import sys
from queue import Queue
from threading import Thread

PROTOCOL = 'VOICETAKE_CLONE:'


def main():
    requests = Queue()

    def read_requests():
        for line in sys.stdin:
            requests.put(line)
        # A closed parent pipe means the API exited/crashed. Release the model
        # immediately, including while inference is running in the main thread.
        os._exit(0)

    Thread(target=read_requests, daemon=True).start()
    # Importing the core API never imports these heavyweight dependencies.
    import torch
    torch.set_num_threads(min(4, os.cpu_count() or 1))
    import numpy as np
    import soundfile as sf
    from voxcpm import VoxCPM

    model = None
    while True:
        line = requests.get()
        try:
            request = json.loads(line)
            with contextlib.redirect_stdout(sys.stderr):
                if model is None:
                    model = VoxCPM.from_pretrained(
                        os.environ['VOICE_TAKE_CLONE_MODEL'], load_denoiser=False,
                        local_files_only=True, optimize=False,
                        device=os.environ.get('VOICE_TAKE_CLONE_DEVICE', 'auto'))
                audio = model.generate(text=request['text'], reference_wav_path=request['reference'],
                    normalize=False, denoise=False, inference_timesteps=10,
                    retry_badcase=True, retry_badcase_max_times=2)
            audio = np.asarray(audio, dtype=np.float32).reshape(-1)
            rate = model.tts_model.sample_rate
            if not audio.size or not np.isfinite(audio).all() or len(audio) > rate * 180:
                raise ValueError('The model produced invalid or excessive audio.')
            peak = float(np.max(np.abs(audio)))
            if peak < 0.0001:
                raise ValueError('The model produced silent audio.')
            if peak > 0.98:
                audio *= 0.98 / peak
            output = Path(request['output'])
            temporary = output.with_suffix('.tmp.wav')
            sf.write(temporary, audio, rate, subtype='PCM_16')
            temporary.replace(output)
            output.chmod(0o600)
            reply = {'ok': True, 'sample_rate': rate}
        except Exception as error:
            # Do not return raw model errors or private filesystem paths to the browser.
            print(type(error).__name__ + ': ' + str(error), file=sys.stderr, flush=True)
            reply = {'ok': False, 'error': 'Local voice generation failed. Check the private worker log and retry.'}
        print(PROTOCOL + json.dumps(reply), flush=True)


if __name__ == '__main__':
    main()
