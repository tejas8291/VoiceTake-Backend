# Character identity metadata

Scene accepts an optional character_id string, validated as a 36-character UUID. It defaults to null, so existing requests/drafts remain valid. Project libraries and character names live in the frontend's existing browser storage; the API does not resolve profile definitions or infer settings. Each scene still submits its concrete voice, delivery, speed, gain and pauses through the existing validated fields. IDs are metadata, never spoken text or subtitle text.

Generation, saved take retrieval, retakes and historical restore preserve the ID. Existing immutable snapshots retain the settings used for their audio. Changing a frontend profile does not change historical audio. Provider, voice and language restrictions are unchanged. No paid API, new endpoint, database schema, model or audio finishing change is introduced.

Tests validate legacy requests, invalid IDs, identity through full generation/retake/restore, and subtitle text/order. Existing recovery conservatively fingerprints scene metadata and engine source, so changed identity or source can invalidate interrupted generation checkpoints; explicit recovery remains required.
