# English narration correction — 4 December 2026

English adult presets previously used basic eSpeak while Hindi used Kokoro. Route the existing English adult voice IDs through speakers already installed in the same optional Kokoro pack: Clear narrator → am_michael, Warm narrator → af_heart, Deep narrator → am_adam. Hindi synthesis and personal voice cloning are unchanged. Missing optional model and unmapped presets retain their existing fallback.

The English adapter preserves paragraph punctuation and model pauses (`trim=False`), calibrates model speaking rate by voice, caps PCM peaks, and converts native 24 kHz audio to the existing 22.05 kHz take format. It does not shift pitch or stretch combined narration. Existing line speed, gain, pause and export controls still apply. The adapter participates in checkpoint fingerprints to prevent reuse of obsolete generation audio.

Validation: all 77 backend tests passed. Real temporary-store API generation of the reported 82-word paragraph produced Clear 30.95 s / 159 WPM, Warm 29.90 s / 164.5 WPM, Deep 32.575 s / 151 WPM. All WAV/MP3 exports decoded; SRT text matched the input. Automated signal checks reported no warnings. A two-line test also checked leading pause and speed settings. No subjective naturalness score or word-level pronunciation guarantee is claimed.

Existing takes remain unchanged; generate a new English take to hear this correction. Child/elder fallback voices and the separate personal voice cloning engine are outside this fix. Physical-device playback and user listening approval remain pending.

## Remaining presets and Hindi/Hinglish follow-up

All six generic English presets now use installed Kokoro speakers, adding Bright storyteller → af_sky, Gentle elder → af_sarah and Gravelly elder → am_santa. The supplied English paragraph measured 150.1, 159.5 and 144.7 WPM respectively after voice-specific model pacing. These are tonal presets, not verified speaker ages.

For Hindi and Hinglish, generic presets now use the existing Hindi neural path instead of eSpeak: Bright/Warm/Gentle → hf_alpha; Clear → hm_omega; Deep/Gravelly → hm_psi. No age simulation or pitch shifting is applied. The installed Hindi pack has no dedicated child or older-adult speakers; the voice picker explicitly discloses its adult-speaker fallback. Existing native Hindi Omega/Psi/Alpha synthesis is unchanged. Hinglish still needs Hindi words in Devanagari; arbitrary Romanized Hindi pronunciation is not guaranteed.

Regression suite: 79 backend tests passed. Real audio validation covers six generic voices in each of English, Hindi and Hinglish, using temporary stores and verifying WAV/MP3/SRT exports. See local validation artifacts for per-voice timings. Human approval of every age/language combination remains pending.

## Age-label correction (supersedes the follow-up mappings above)

The adult-to-child/elder substitutions described above were rejected during user listening. All three age presets (young-bright, senior-soft, senior-low) are now explicitly unavailable in English, Hindi and Hinglish. They remain in the catalog with empty supported languages, no preview URL and a clear explanation so saved draft IDs are not silently replaced. API generation, resume and preview reject them with an actionable 422; the speech adapter also rejects direct use. Existing exported files are preserved.

Only the three generic adult presets and the existing native Hindi voices remain available. Tests verify male English IDs use male Kokoro speakers and feminine uses a female speaker. No true age-specific support or subjective listening approval is claimed. A compatible verified age-specific model would be needed before re-enabling those options.
