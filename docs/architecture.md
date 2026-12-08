# Backend architecture

The backend is an independent Python package. Start it from the backend folder using the existing command: `python -m uvicorn voice_take.main:app --host 127.0.0.1 --port 8000`.

```text
src/voice_take/
  main.py                         Stable Uvicorn entry point
  api/application.py              FastAPI wiring, local guards, routes and job coordination
  schemas/requests.py             Pydantic request contracts and validation
  domain/voices.py                 Voice catalog and language helpers
  services/
    speech.py                     Speech adapters, aliases and ordered narration assembly
    kokoro.py                     Local ONNX/Kokoro and Hindi phonemization
    english.py                    Optional English Kokoro voice routing and pacing
  audio/
    processing.py                 FFmpeg, PCM conversion and finishing
    quality.py                    Read-only audio signal checks
  generation/
    checkpoints.py                Recovery fingerprints and atomic line checkpoints
    line_history.py               Version validation and audio-only restores
  repositories/take_repository.py SQLite metadata, settings and process ownership
  voice_cloning/                  Optional profile API, repository, audio checks and isolated worker
```

## Dependency rules

The API coordinates schemas, services, generation helpers, audio and repositories. Schemas depend on domain contracts. Lower-level packages do not import API handlers. `main.py` exports only `app`; tests needing application state explicitly import `voice_take.api.application`. There are no duplicate implementations or legacy forwarding modules for every moved file.

Use snake_case for modules/functions, PascalCase for classes, and explicit absolute package imports. SQLite access belongs to the repository. Audio processing does not acquire HTTP responsibilities. Providers remain behind the current speech adapters; this reorganization does not replace Kokoro or add a paid service.

## Compatibility and data safety

API routes, request constraints, response fields and OpenAPI operation names remain unchanged. Runtime `.voice-take`, model files, SQLite and environment files remain in their existing locations relative to the backend working directory. The entry point and README startup commands remain unchanged.

Engine fingerprints now explicitly resolve the eight synthesis source files from the package root. This prevents silently treating missing old source paths as a valid engine. A code release can conservatively invalidate interrupted checkpoints; completed take exports remain available. Retake recovery retains its existing changed-engine restrictions.

## Validation and known limits

Run `python -m unittest discover -s tests -v`. Tests cover generation, recovery after process exit, duplicate requests, retakes/restores, pronunciation and WAV/MP3/SRT exports. Architecture tests verify the public entry point, lower-layer import boundaries, and that changes to relocated synthesis code change recovery identity.

`api/application.py` still owns substantial job/preview coordination and process-local provider state. Future extraction should introduce explicit service dependencies, with existing recovery/concurrency tests as guards. This is not a distributed worker architecture or a public multi-user service. Authentication, record ownership and rate limits remain intentionally unimplemented for the current local workflow.

The optional `voice_cloning` feature is documented in [local-voice-cloning.md](local-voice-cloning.md). It never imports model dependencies into the core API. Only saved, reviewed `local_<uuid>` voices use its adapter; existing narration providers remain unchanged.
