# VoiceTake Studio Backend

**Local narration, line retakes and audio exports for VoiceTake Studio.**

This Python/FastAPI service powers the companion [React + TypeScript frontend](https://github.com/tejas8291/VoiceTake-Frontend). It generates speech, tracks jobs, stores local take metadata, applies pronunciation rules and exports WAV, MP3 and timed SRT captions.

**Hosting status: local only. No public API or live website is deployed.** The local API runs at **http://127.0.0.1:8000**, its interactive documentation at **http://127.0.0.1:8000/docs**, and the companion UI at **http://127.0.0.1:5173/** after both processes start. These addresses work on the computer running the services; they are not public demo links.

For the visual walkthrough, see the frontend's [demo screenshot gallery](https://github.com/tejas8291/VoiceTake-Frontend/tree/ce97d5d0cc812a99460c95e329b2b994df7188c2/docs/demo). The screenshots describe that development branch; check its merge status before assuming `main` looks identical.

## Engines and features

- **Kokoro ONNX:** built-in adult Hindi and English speakers, using the installed model/voice pack. Hindi/Hinglish processing uses the existing Hindi pronunciation pipeline.
- **eSpeak NG:** part of the phonemization/basic fallback pipeline. A basic fallback is not equivalent to neural voice quality.
- **FFmpeg:** PCM processing, sample-rate conversion and MP3 export.
- **SQLite and local files:** take metadata, pronunciation dictionaries, job/checkpoint state and generated audio.
- **Optional My Voice:** separate local VoxCPM2 worker with reference checks, a real generated preview and explicit approval before Studio use. Kokoro itself does not clone uploaded voices.
- **Editing:** per-line speed, gain and silence controls, segment preview, retakes and saved line versions.
- **Recovery:** completed line checkpoints can be reused after validation; interrupted jobs require explicit Resume.

Language support is English, Hindi and Hinglish according to the selected voice/engine. Write Hindi words in Devanagari. Romanized Hindi, every pronunciation and expressive acting are not guaranteed. Kokoro presets use supported pacing/pauses/levels, not true emotion prompting.

**Childlike and older-adult presets are deferred and unavailable.** Unsupported selections are rejected; adult female/male voices are not substituted to imply an age-specific narrator. Existing completed audio is preserved.

## Run locally

Use **Python 3.12** and **Node.js 22+**. Start in the backend repository root so configuration, model and runtime data paths resolve correctly.

### Windows PowerShell

```powershell
git clone https://github.com/tejas8291/VoiceTake-Backend.git
cd VoiceTake-Backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
npm --prefix demo-engine ci
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn voice_take.main:app --host 127.0.0.1 --port 8000
```

Copy `.env.example` only on a fresh setup; do not overwrite an existing `.env` with working settings. The default `VOICE_TAKE_PROVIDER=demo` uses the local pipeline. No paid API key is required for that mode.

### macOS / Linux

```sh
git clone https://github.com/tejas8291/VoiceTake-Backend.git
cd VoiceTake-Backend
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-deps -e .
npm --prefix demo-engine ci
cp -n .env.example .env
.venv/bin/python -m uvicorn voice_take.main:app --host 127.0.0.1 --port 8000
```

In another terminal, follow the [frontend instructions](https://github.com/tejas8291/VoiceTake-Frontend#run-locally). Keep both processes running, then open **http://127.0.0.1:5173/**.

## Install neural Kokoro voices

The basic setup above does not include model weights. Stop the API, install the optional runtime and download the required assets before expecting the neural narration shown in demos.

Windows:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[kokoro]"
New-Item -ItemType Directory -Force .voice-take\kokoro
```

macOS/Linux:

```sh
.venv/bin/python -m pip install -e '.[kokoro]'
mkdir -p .voice-take/kokoro
```

Save the [quantized ONNX model](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/main/onnx/model_quantized.onnx) and [voice pack](https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/voices-v1.0.bin) as:

```text
.voice-take/kokoro/model_quantized.onnx
.voice-take/kokoro/voices-v1.0.bin
```

Restart the API. Hindi speakers are Omega (`hm_omega`), Psi (`hm_psi`) and Alpha (`hf_alpha`). English adult presets map to `am_michael`, `af_heart` and `am_adam` in the corrected adapter. Availability depends on installed assets. Generate a new take to hear a changed engine; existing exported audio does not change retroactively.

The English adapter and age-preset corrections were developed on `fix/english-neural-narration` (PR #12). Until that PR merges, `main` may not contain those changes. Use compatible frontend/backend versions and preserve uncommitted work before switching or pulling branches.

## Optional personal voice cloning

Follow [local My Voice setup](docs/local-voice-cloning.md). Its setup script creates a separate Python environment and downloads the VoxCPM2 model; these assets are several GB and are not included in Git.

Record or upload **30–120 seconds** of clean solo speech, using your own voice or the speaker's permission. The workflow checks measurable signal properties, generates a comparison sentence and requires approval before saving a Studio narrator. It does not prove speaker identity, detect every noise source or promise exact similarity. CPU generation can be slow; device performance and each language still need listening tests.

This optional feature does not replace Kokoro and introduces no paid provider. Keep its model, environment and voice-profile files local.

## Architecture

```text
src/voice_take/
  api/             FastAPI routes and job coordination
  schemas/         Request validation
  domain/          Voice catalog and language contracts
  services/        Speech adapters and phonemization
  audio/           Finishing, encoding and quality checks
  generation/      Checkpoints, recovery and line history
  repositories/    SQLite metadata
  voice_cloning/   Optional isolated profile/worker workflow
  main.py          Stable Uvicorn entry point
tests/             Regression tests
demo-engine/       Local eSpeak wrapper
```

See [architecture](docs/architecture.md), [line history](docs/line-take-history.md) and [English/age-preset validation](https://github.com/tejas8291/VoiceTake-Backend/blob/fix/english-neural-narration/docs/validation/english-narration-2026-12-04.md) for current boundaries and limitations.

## Limits and local data

The current request schema permits **20,000 characters per script, 200 lines and 500 characters per line**. Custom leading/trailing pauses are supported within validated bounds. SRT uses actual segment audio boundaries, not word-level alignment.

Runtime data lives in `.voice-take/` relative to this repository. Browser projects/drafts live in the frontend origin's local storage. Pulling Git does not restore SQLite data, model weights, saved profiles, recordings or browser drafts. Back them up separately if needed.

Keep `.env`, credentials, databases, generated audio and model/reference files out of Git. Serve locally on loopback. The current single-machine workflow is not a public multi-user service; hosting needs authentication, ownership checks and resource limits first.

## Verification

```sh
# macOS / Linux
.venv/bin/python -m unittest discover -s tests -v
```

```powershell
# Windows
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Automated checks cover API contracts, recovery, retakes and exports. A screenshot or successful build does not prove natural pronunciation, clone similarity or physical-device playback. Windows setup was reported complete by the owner; the full Windows audio matrix and physical iPhone checks remain pending.

## Ownership

This is source-visible portfolio code, not a general open-source release. See [COPYRIGHT.md](COPYRIGHT.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Third-party models retain their own terms; VoiceTake integrates existing Kokoro and VoxCPM2 models rather than training them.
