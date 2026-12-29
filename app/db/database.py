import sqlite3
from contextlib import closing

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    active_job_id INTEGER
);
CREATE TABLE IF NOT EXISTS resumes (
    user_id INTEGER PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    raw_text TEXT NOT NULL,
    profile_json TEXT,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    jd_text TEXT NOT NULL,
    UNIQUE (user_id, id)
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    job_id INTEGER NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    FOREIGN KEY (user_id, job_id) REFERENCES jobs(user_id, id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS reports (
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    cache_key TEXT NOT NULL,
    report TEXT NOT NULL,
    outreach TEXT,
    PRIMARY KEY (user_id, cache_key)
);
"""
class Database:
    def __init__(self, path):
        self.path = path
        with closing(self._connect()) as conn:
            conn.executescript(SCHEMA)

    def _connect(self):
        conn = sqlite3.connect(self.path)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA secure_delete = ON")
        return conn

    def save_resume(self, user_id: int, raw_text: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "INSERT OR IGNORE INTO users (user_id) VALUES (?)", (user_id,)
            )
            conn.execute(
                "INSERT INTO resumes (user_id, raw_text) VALUES (?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET raw_text = excluded.raw_text, "
                "profile_json = NULL, updated_at = CURRENT_TIMESTAMP",
                (user_id, raw_text),
            )

    def get_resume(self, user_id: int):
        with closing(self._connect()) as conn:
            return conn.execute(
                "SELECT raw_text, updated_at FROM resumes WHERE user_id = ?",
                (user_id,),
            ).fetchone()

    def delete_user(self, user_id: int) -> bool:
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
            return cursor.rowcount > 0

    def save_profile(self, user_id: int, raw_text: str, profile_json: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "UPDATE resumes SET profile_json = ? "
                "WHERE user_id = ? AND raw_text = ?",
                (profile_json, user_id, raw_text),
            )

    def get_profile(self, user_id: int):
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT profile_json FROM resumes WHERE user_id = ?", (user_id,)
            ).fetchone()
        return row[0] if row else None

    def save_job(self, user_id: int, jd_text: str) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute("INSERT OR IGNORE INTO users (user_id) VALUES (?)", (user_id,))
            job_id = conn.execute(
                "INSERT INTO jobs (user_id, jd_text) VALUES (?, ?)", (user_id, jd_text)
            ).lastrowid
            conn.execute(
                "UPDATE users SET active_job_id = ? WHERE user_id = ?", (job_id, user_id)
            )

    def get_active_job(self, user_id: int):
        with closing(self._connect()) as conn:
            return conn.execute(
                "SELECT jobs.id, jobs.jd_text FROM users "
                "JOIN jobs ON jobs.id = users.active_job_id "
                "AND jobs.user_id = users.user_id WHERE users.user_id = ?",
                (user_id,),
            ).fetchone()

    def get_report(self, user_id: int, key: str):
        with closing(self._connect()) as conn:
            return conn.execute(
                "SELECT report, outreach FROM reports "
                "WHERE user_id = ? AND cache_key = ?",
                (user_id, key),
            ).fetchone()

    def save_report(self, user_id: int, key: str, report: str, outreach=None):
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "INSERT OR REPLACE INTO reports VALUES (?, ?, ?, ?)",
                (user_id, key, report, outreach),
            )

    def add_exchange(self, user_id: int, job_id: int, question: str, answer: str):
        with closing(self._connect()) as conn, conn:
            conn.executemany(
                "INSERT INTO messages (user_id, job_id, role, content) "
                "VALUES (?, ?, ?, ?)",
                [(user_id, job_id, "user", question),
                 (user_id, job_id, "assistant", answer)],
            )

    def get_history(self, user_id: int, job_id: int, limit: int = 6):
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT role, content FROM messages "
                "WHERE user_id = ? AND job_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, job_id, limit),
            ).fetchall()
        return [{"role": r, "content": c} for r, c in reversed(rows)]