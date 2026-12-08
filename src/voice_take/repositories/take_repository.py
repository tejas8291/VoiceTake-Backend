"""Local persistence for immutable takes and editable creator preferences."""
import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


class Store:
    def __init__(self, root: Path):
        self.root = root

    def connect(self):
        return closing(sqlite3.connect(self.root / "studio.sqlite3"))

    def initialize(self):
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.connect() as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS takes (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)
            for (payload,) in db.execute("SELECT payload FROM takes"):
                take = json.loads(payload)
                if take["status"] in {"queued", "running"}:
                    take.update(status="interrupted" if take.get("recovery") else "failed",
                                error="Generation was interrupted. Resume to continue saved lines." if take.get("recovery") else "Generation was interrupted. Generate a new take.")
                    if "progress" in take:
                        take["progress"].update(stage=take["status"], current_line=None)
                    db.execute("UPDATE takes SET payload = ? WHERE id = ?",
                               (json.dumps(take), take["id"]))

    def save(self, take):
        with self.connect() as db, db:
            db.execute("INSERT OR REPLACE INTO takes VALUES (?, ?)",
                       (take["id"], json.dumps(take)))

    def get(self, take_id):
        with self.connect() as db:
            row = db.execute("SELECT payload FROM takes WHERE id = ?", (take_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def settings(self, key, fallback):
        with self.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else fallback

    def update(self, key, value):
        with self.connect() as db, db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, json.dumps(value)))

    @contextmanager
    def owner(self):
        """Only one local API process may recover or operate this database."""
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        handle = (self.root / 'worker.lock').open('a+b')
        try:
            import os
            if os.name == 'nt':
                import msvcrt
                handle.write(b'0')
                handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            raise RuntimeError('Another VoiceTake backend already owns this data directory.') from None
        try:
            yield
        finally:
            handle.close()

    def latest_job(self, project_id):
        with self.connect() as db:
            rows = db.execute('SELECT payload FROM takes ORDER BY rowid DESC').fetchall()
        for (payload,) in rows:
            take = json.loads(payload)
            if take.get('project_id') == project_id and take.get('recovery'):
                return take
        return None

    def matching_job(self, signature, request_id=None):
        with self.connect() as db:
            rows = db.execute('SELECT payload FROM takes ORDER BY rowid DESC').fetchall()
        takes = [json.loads(payload) for (payload,) in rows]
        # An explicit request identity takes precedence over newer signature matches.
        if request_id:
            for take in takes:
                recovery = take.get('recovery', {})
                if recovery.get('request_id') == request_id:
                    if recovery.get('signature') != signature:
                        raise ValueError('This request ID already belongs to different generation settings.')
                    return take
        for take in takes:
            recovery = take.get('recovery', {})
            if recovery.get('signature') == signature and (take['status'] != 'ready' or take.get('line_restore')):
                return take
        return None
