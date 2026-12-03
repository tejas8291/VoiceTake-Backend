# Local My Voice experiment

## Scope and acceptance

Keep Kokoro and all existing voices, jobs, projects, retakes and exports. Add an isolated optional VoxCPM2 worker and a new local voice-profile workflow: consent → record/upload → reference checks → synthesized preview → explicit approval → Studio selection. Never substitute a stock voice if a clone is unavailable. No paid service or external recording upload is introduced.

Reference recordings must decode to 30–120 seconds of mono speech. Check measured level, clipping and excessive silence; do not claim to detect every noise source or verify the speaker's identity. Retain the original decoded recording and select a suitable 12-second conditioning excerpt. Profiles are immutable; a different recording creates a different profile. Save a profile for selection only after a real generated preview and explicit approval. Failed previews stay retryable. Delete removes reference/profile/preview files while existing completed takes remain available.

## Boundaries

`voice_cloning/` owns the optional feature: request schemas, router, repository, reference audio analysis, model process adapter and isolated worker. It uses the existing generation lock. The core backend must not import PyTorch or VoxCPM. The child process uses a separate Python environment, a pre-downloaded local model and offline loading. No automatic model downloads during generation. Model/reference digests participate in clone checkpoint identity. Existing Kokoro request behavior remains unchanged.

Frontend code lives in `features/myVoice/`, with recording lifecycle, real microphone visualization, guided recording, generated A/B preview and profile management separated. Home opens a native recording dialog in place; the existing My voice library tab also manages saved profiles. No fake microphone animation or fake generated voice is used.

## Validation plan

Test invalid/oversized/short/silent/clipped uploads, consent, reference selection, profile persistence, preview failure/retry, approve-before-preview rejection, immutable identity, deletion, busy operations, optional engine missing, worker timeout/crash, cloning selection, retake/recovery and existing exports. Run existing backend and frontend suites. Record real model/hardware validation separately from mocked contract tests. Physical microphone, Windows performance and subjective Hindi/English/Hinglish similarity require device/listener testing.

## Set up on Windows (PowerShell)

Start in the backend repository folder after the normal backend setup from README. Python 3.12 and Node.js 22 remain the normal application prerequisites.

```powershell
.\.venv\Scripts\python.exe scripts\setup_voice_cloning.py --download-model
.\.venv\Scripts\python.exe -m uvicorn voice_take.main:app --host 127.0.0.1 --port 8000
```

The setup creates `.runtime/voice-clone-venv` and downloads a pinned official `openbmb/VoxCPM2` snapshot under `.voice-take/models/voxcpm2`. Download size is several GB; setup needs internet, but generated recordings are processed locally. The optional model uses no ElevenLabs key. It does not install PyTorch into the core `.venv` or modify Kokoro.

In the separate frontend repository, run `npm ci` then `npm run dev`. Open `http://127.0.0.1:5173`, choose **Record your voice** to open the Home recording room, and follow the guide. Model weights, recordings, environment files and profiles are deliberately absent from Git. A fresh clone needs this setup; the code alone cannot supply model weights or personal recordings.

On macOS/Linux, use `.venv/bin/python scripts/setup_voice_cloning.py --download-model` and the existing API startup command. The default optional interpreter is `.runtime/voice-clone-venv/bin/python`; Windows uses `Scripts/python.exe` automatically. If the interpreter or model lives elsewhere, set `VOICE_TAKE_CLONE_PYTHON` and `VOICE_TAKE_CLONE_MODEL` to absolute local paths in backend `.env`. Never put these paths or keys in client environment variables.

`VOICE_TAKE_CLONE_DEVICE=auto` chooses a supported runtime. CPU inference can be much slower than audio playback. A 16 GB RAM laptop is not equivalent to an 8 GB VRAM GPU. Windows CPU performance, physical microphone behavior and subjective voice similarity remain device-test items. Preview requests have a ten-minute worker timeout; long scripts have per-line jobs/checkpoints as before. Model-specific emotion control is not exposed in this experiment: current line controls use the existing pacing, pauses and gain pipeline.

## Data lifecycle and rollback

Profiles live in `.voice-take/voice-profiles/<uuid>/`: decoded `recording.wav`, immutable 12-second `reference.wav`, the latest real `preview.wav`, and an atomic `profile.json` manifest. Uploads require consent; raw uploaded container files are temporary and are removed after decoding. Permission to record/clone is asserted by the user; it is not automatic identity verification. Quiet/background-sound guidance remains essential because signal checks do not establish noise-free speech.

The UI needs explicit listening/confirmation before saving a profile. References and model fingerprints are checked before selection/generation. A changed model requires a new preview and approval; a missing or corrupt reference is rejected. Deletion removes that profile and its recordings/previews. Existing take exports remain untouched, but future retakes/resume needing the deleted reference cannot run. There is no account isolation or public-hosting claim; use the existing localhost-only workflow.

Set `VOICE_TAKE_LOCAL_CLONING=0` and restart the API to disable the feature without deleting profiles or affecting Kokoro. Re-enable to recover profiles. Remove the optional runtime/model manually only after deciding to abandon the experiment. No automatic cleanup deletes personal data.

## Dependencies and attribution

The optional adapter uses `voxcpm==2.0.3` from PyPI and the official `openbmb/VoxCPM2` snapshot `7936080b41163874f38610f46f438e2c0757f9fd`. VoxCPM2 code/weights are published under Apache-2.0. Keep upstream license notices if redistributing them. This repository contains an original integration adapter, not vendored model weights or copied upstream implementation. See https://github.com/OpenBMB/VoxCPM and https://huggingface.co/openbmb/VoxCPM2.

## Validation on the development Mac

On 3 December 2026, the isolated VoxCPM 2.0.3 runtime and pinned VoxCPM2 weights loaded successfully on a 16 GB Mac using CPU. A Kokoro-generated synthetic reference was used only for pipeline checks, not human voice-similarity evaluation. Three distinct 48 kHz WAVs were generated: Hindi 1.44 s (33.05 s generation including first model load), English 1.44 s (13.56 s), and mixed-script Hinglish 1.28 s (13.90 s). Output PCM was non-empty and sample peaks were below full scale. These short outputs do not establish complete-word accuracy, naturalness, emotion, long-story stability or similarity to a human recording.

The complete local backend suite passed 72 tests. Frontend production build, strict TypeScript, import-boundary checks and the three existing script/pronunciation/character suites passed. Physical microphone behavior, Windows performance and subjective listening remain user/device validation items. No synthetic reference is presented as a real user's cloned voice.
