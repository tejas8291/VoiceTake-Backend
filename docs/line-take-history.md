# Line versions and restore

Studio exposes Line versions under the active line. Comparison plays existing PCM-derived WAV files; it never calls TTS. Current and earlier versions have independent players, with only one audio element playing at a time. The current version plus distinct earlier audio/text/settings are listed in reverse ancestor order. Copies of the same line across unrelated retakes are deduplicated.

## Safe identity

A complete generation starts a new history. Retakes and restores preserve the number and order of lines and link to their immutable parent. GET /api/takes/{id}/segments/{index}/history only follows that take's ancestors. It does not match arbitrary line numbers across separate script generations or projects. It checks compatible project, provider, narrator, language, gap and line count. Missing legacy ancestry cannot be reconstructed.

## Restore

POST /api/takes/{id}/segments/{index}/restore accepts source_take_id, request_id (UUID) and keep_timing. It validates the source is in the selected take's history, verifies sample rates, audio checksums where available, nonempty/even PCM and timing metadata. It creates a new take by copying all current segments except the restored line. The restored line's historical text, settings and speech frame bounds are copied too. Existing takes and other draft lines are preserved. Global dictionaries are not rolled back; restored audio is the exact historical recording, even if a pronunciation rule has since changed.

With fixed timing, a shorter line is padded and a longer one rejected rather than trimmed or sped up. Without fixed timing, following captions move to the actual new boundaries. All WAV and SRT exports are rebuilt in order; MP3 uses the existing FFmpeg download conversion. Audio is not resampled, normalized or synthesized during restore.

The single existing worker lock excludes simultaneous generation/restoration. A repeated request ID or identical restore request reuses the saved result; conflicting request IDs are rejected. All files are completed before the new ready take is published in SQLite. A disconnected browser can discover the ready take through the existing project job endpoint. A crash before publication leaves originals unchanged; retry repeats only copying/assembly. Partial unpublished folders are retained, not automatically deleted. There is no background resumable restore job.

No database schema, provider or model change is required. The new ready take carries recovery checkpoints so later retakes and audio review can validate it normally. A user cannot restore when the script length/gap or other draft lines differ from the selected take. The historical line replaces that one draft line; other unsaved edits are never silently discarded.

## Limits

No per-line favourite, version deletion, automatic quality ranking or cross-generation line matching is included. Old takes without valid frame metadata cannot safely restore those lines. Source data with no stored checksum can only be structurally validated. Restore copies a complete take, increasing disk use, and assembles audio in memory like the existing export path. Physical mobile devices need user testing.
