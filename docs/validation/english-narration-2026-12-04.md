# English narration correction — 4 December 2026

English adult presets previously used basic eSpeak while Hindi used Kokoro. Route the existing English adult voice IDs through speakers already installed in the same optional Kokoro pack: Clear narrator → am_michael, Warm narrator → af_heart, Deep narrator → am_adam. Hindi synthesis and personal voice cloning are unchanged. Missing optional model and unmapped presets retain their existing fallback.

The English adapter preserves paragraph punctuation and model pauses (`trim=False`), calibrates model speaking rate by voice, caps PCM peaks, and converts native 24 kHz audio to the existing 22.05 kHz take format. It does not shift pitch or stretch combined narration. Existing line speed, gain, pause and export controls still apply. The adapter participates in checkpoint fingerprints to prevent reuse of obsolete generation audio.

Validation: all 77 backend tests passed. Real temporary-store API generation of the reported 82-word paragraph produced Clear 30.95 s / 159 WPM, Warm 29.90 s / 164.5 WPM, Deep 32.575 s / 151 WPM. All WAV/MP3 exports decoded; SRT text matched the input. Automated signal checks reported no warnings. A two-line test also checked leading pause and speed settings. No subjective naturalness score or word-level pronunciation guarantee is claimed.

Existing takes remain unchanged; generate a new English take to hear this correction. Child/elder fallback voices and the separate personal voice cloning engine are outside this fix. Physical-device playback and user listening approval remain pending.
