# Backend contributor instructions

- Read docs/architecture.md before adding or moving source modules.
- Keep the documented voice_take.main:app entry point stable. Put API wiring in api, request validation in schemas, SQLite access in repositories, and speech/audio/recovery logic in their corresponding packages.
- Lower-level packages must not import API handlers. Use explicit imports, snake_case modules/functions and PascalCase classes.
- Preserve endpoint contracts, model/provider behavior and runtime data paths unless the task explicitly changes them.
- Update generation/checkpoints.py source paths when synthesis-related modules move. Missing paths must not silently weaken checkpoint identity.
- Run python -m unittest discover -s tests -v for structural changes. Use temporary stores for tests; never operate on real project data.
- Do not commit environment files, credentials, virtualenvs, databases, generated audio, model binaries or local backups.
- Preserve unrelated work. Use a named branch and descriptive scoped commit; do not alter Git identity or reset/clean uncommitted work.
