# Durable local generation recovery

Keep one local backend owner and one generation worker. Persist resolved generation inputs, pronunciation snapshot, engine identity, retake lineage, per-line checksum/byte count/frame metadata and synthesis fingerprint in existing SQLite take payloads. Write each PCM atomically before checkpoint commit; retain completed files on failure. No credentials in manifests or public responses.

Startup changes stale queued/running jobs into interrupted; never auto-resume. A resume request supplies the current draft for full narration or resumes the saved immutable retake. Validate checkpoints against fingerprints and checksums, regenerate invalid/missing lines, assemble WAV/MP3/SRT only after every line is present. Text changes invalidate the line and neighbour context; language/voice/pronunciation/engine/global settings conservatively invalidate all lines. Duplicate identical requests reconnect; request IDs survive lost responses. Conflicting jobs return 409. A process lock prevents unsupported multiple backend instances from marking active jobs interrupted.

Browser polls the server's latest project job, including after reload and transient disconnection. Active job identity is recorded immediately, terminal takes added once. Failed/interrupted jobs offer explicit Resume/Retry, completed/remaining counts and validation explanation. Existing drafts, ready takes and retakes stay compatible; legacy failures without recovery data require a new generation.

Validate subprocess interruption/restart, per-line reuse and corruption, duplicate requests, changed script/settings/pronunciations, retake lineage, exact export order/caption count, frontend reconnect/draft persistence, build and existing tests. This remains single-machine, one-worker; no distributed queue or public multi-user support.

## Verified behavior

- 32 backend tests pass locally, including a child process exiting inside synthesis, SQLite startup recovery, duplicate requests, missing and same-length corrupt PCM, changed script/neighbour pauses/voice/gap/pronunciations/engine, numeric default normalization, retake recovery and ordered WAV/MP3/SRT output.
- A local real Kokoro 12-line job was force-exited immediately before line 3. On normal restart it remained interrupted with 2 saved / 10 remaining until Resume was clicked. The two saved PCM hashes and file modification times stayed unchanged through completion.
- Browser refresh while running and while resuming reattached to the same server job. A disconnected poll retries automatically; each request has a 10-second timeout. Completion is added once to the originating project, including when a response arrives near project navigation.
- The resumed 76.874666-second audio decoded as WAV and MP3; SRT contained exactly the 12 original texts in order.
- Desktop/mobile recovery screenshots were captured; 390px width showed no horizontal overflow. Frontend TypeScript, build and script-import checks pass.

## Operational limits

Run a single local backend process against a local persistent data directory. Multiple workers are intentionally rejected by an OS file lock. Resume is explicit and checks original project ownership. Local drafts still live in browser storage. Pre-feature failed takes without checkpoints cannot be recovered. Full-story resumes use current draft settings; changed retake-wide settings require a new full narration, and a missing/corrupt immutable source segment cannot be repaired by retaking another line. Engine/source changes conservatively invalidate audio; restart the backend after model or synthesis dependency updates. This does not recover a deleted database, unavailable disk, or the in-flight line that had not reached an atomic checkpoint. Failed-job storage is retained and currently needs manual maintenance. Physical Windows/iPhone tests and a 200-line live recovery stress run remain unverified. No new external infrastructure or TTS provider is introduced.

## Other roadmap items

Pronunciation preview/shared dictionary: available; automatic risky-word detection: pending. User-facing post-generation quality checker: pending. Actual duration/manual pause and speed controls: available; target-duration automation: pending. Take history/previous-take comparison: available; per-line favourites/version restoration/deletion: pending. Per-line speakers/saved narrator presets: available; named reusable character profiles: pending. None of these additional features is implemented by this recovery change.
