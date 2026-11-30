# Long scripts — bounded generation

Support up to 200 scenes and 20,000 Unicode code points, keeping the 500-character scene bound. Frontend import preserves every scene in order or blocks import with a clear error; never truncate. Editor displays 20-line sections using global scene indexes. Each section is navigation only; one generation produces a complete take, WAV/MP3 and SRT. Existing progress, project persistence, previews and per-line retakes work across section boundaries. Backend enforces matching generation and retake bounds. Existing drafts and API shapes remain compatible. No model or pronunciation changes.

Limits are bounded for a local single-user service. This does not add durable job resume or independently generated chapter merging; failed/interrupted jobs still require a new generation.

Validation: import 60 Hindi lines exceeding old bounds without loss, validate 200/201-line and 20,000/20,001-character boundaries; generate 30 scenes with deterministic test audio, verify captions and last-line retake.
