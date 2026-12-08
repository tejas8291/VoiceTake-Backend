# VoiceTake local validation — 8 December 2026

## Scope and environment

Audited the existing React/TypeScript frontend and FastAPI backend on macOS with installed Kokoro models, eSpeak and FFmpeg. Used a separate SQLite database, generated-audio directory and browser origin (5191/8011). Existing creator projects, personal voice recordings and normal services were not used or overwritten. No model replacement or audio tuning was made.

## Results

- Backend: 82 unittest tests passed in 14.428 seconds.
- Frontend: script import, pronunciation, character profiles, personal-voice preview contracts, Home, voice descriptions and project-saving scripts passed; TypeScript and Vite production build passed.
- Real generation recovery: a 36-line Hindi story was interrupted by an actual API process exit after 8 completed lines. After restart the browser showed 8 saved / 28 remaining and required Resume. All eight saved PCM hashes remained unchanged. Exactly 36 line renders occurred across both processes, with no repeated completed lines.
- Combined Hindi WAV: 98.165 seconds at 24 kHz. Its PCM exactly matched the 36 segment files concatenated in order. SRT had 36 correctly ordered captions, exact text and timestamps within 1.1 ms of sample boundaries.
- WAV, MP3 and SRT downloaded through the browser. MP3 decoded successfully with FFmpeg. Browser WAV playback advanced normally.
- Refresh during active generation reconnected to the existing job, including after Resume.
- Individual line 36 preview succeeded. Retake produced a second take with the edited final sentence; the first 35 segment files were byte-identical and the original full take remained available. Previous-take comparison opened correctly.
- New project creation opened Studio, project renaming persisted across reload, and a fresh English sample generated successfully (6.725 seconds). This verifies functionality, not subjective pronunciation or naturalness.
- Home, Studio, Projects, Voice Library and Help had no horizontal overflow at 320, 390, 768, 1366 and 1920 px (25 route/width checks). The final script line remained editable with the mobile bottom player visible.

## Defects fixed

1. Request identity: a newer job with the same synthesis signature could bypass an older explicitly reused request ID belonging to different settings. Request-ID validation now runs before signature deduplication. A regression test first reproduced the issue, then passed with the fix.
2. Stale project saves: a stale browser tab could overwrite newer saved projects. A writer now compares the snapshot originally loaded with the current saved value and refuses stale saves with a copy/reload warning. Tests cover sequential stale saves, reload recovery, identical snapshots, storage errors and a change between load and first save. Browser testing confirmed the warning and that reloading the first tab retained its newer project name.

The frontend test was added to CI. Read-only independent code review found no further backend regression or hook-integration issue.

## Limits and follow-up

- The localStorage comparison and write are not an atomic cross-tab transaction. Near-simultaneous writes can still race; this change detects stale snapshots, not every concurrency scenario. Web Locks or transactional storage would be a separate hardening task.
- Missing/corrupt checkpoints, changed settings and duplicate resume requests have automated regression coverage. The real process-exit test specifically covered intact saved files; it did not repeat every corruption case with the real model.
- Real microphone capture, personal-speaker similarity, physical Windows and iPhone/Safari playback/downloads were not revalidated in this audit. Browser width simulation does not replace physical-device testing.
- No subjective claim that every voice pronounces every word correctly. Alpha's reported lisp/naturalness issue still needs focused listening and reference comparison. Dedicated childlike/older-adult voices remain unavailable as previously agreed.
- Local API host/origin/file access checks were reviewed, but this is not a penetration test or a certification for public multi-user deployment. Authentication, ownership and deployment hardening need a separate release review.
- Synthesis fingerprinting assumes required source files are present; missing-source behavior remains a hardening item.

## Reproduction

Backend: `.venv/bin/python -m unittest discover -s tests -v`.

Frontend: `npm run test:script`, `npm run test:pronunciation`, `npm run test:characters`, `npm run test:voice-preview`, `npm run test:home`, `npm run test:voices`, `npm run test:projects`, `npm run build`.

Real audio artifacts, crash harness, logs and screenshots were retained locally outside Git. Credentials, environment files, SQLite databases, generated audio and personal recordings are not part of this validation commit.
