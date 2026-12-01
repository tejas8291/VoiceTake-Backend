# Audio signal review

GET /api/takes/{id}/quality inspects a finished take's stored mono signed 16-bit PCM segments without modifying files, drafts or audio. Reports use one-based script line numbers. Recheck detects files removed or changed after generation. Recovery checksums, where present, catch same-length corruption. Legacy audio without checksums can only receive structural validation.

Checks: unavailable/empty/odd-byte PCM; invalid speech frame bounds; RMS below approximately -55 dBFS; contiguous samples below -50 dBFS for at least 1.5 seconds within speech; at least three and 0.1% samples near the digital ceiling. Known leading/trailing padding and fixed-timing filler are excluded from signal measurements. Intentional silence inside synthesized speech may still flag.

These are warnings, not quality scores or a guarantee of correct dialogue. There is no ASR, missing/repeated word detection, pronunciation evaluation or automatic retake. Clipping warnings cannot detect all distortion, especially limiting below the digital ceiling. Old metadata without speech boundaries cannot reliably distinguish padding from speech. Failed files cannot be previewed.

The Studio report checks automatically when a ready take is selected, opens on demand, supports Check again and plays existing flagged segments without synthesis. Checks run locally, require no paid service and do not change exports.
