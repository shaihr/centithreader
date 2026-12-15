"""Local SQLite cache (stored outside the git repository in ~/.centithreader/) and archive builder."""

from __future__ import annotations

from collections import Counter, defaultdict
import datetime as dt
import os
from pathlib import Path
import sqlite3
from typing import Any

from .parser import canonical_email, clean_subject

REPO_ROOT = Path(__file__).resolve().parent.parent


def get_safe_state_dir(custom_dir: str | None = None) -> Path:
    """Resolve and secure `~/.centithreader` (forbidding placement inside the public git repo)."""
    if custom_dir:
        state_dir = Path(custom_dir).expanduser().resolve()
    else:
        state_dir = (Path.home() / ".centithreader").resolve()

    # Guardrail: prevent placing plaintext email cache or OAuth tokens inside the git repository
    try:
        state_dir.relative_to(REPO_ROOT)
        raise ValueError(
            f"Refusing to store plaintext cache/tokens inside git repository ({state_dir}). "
            "Use the default ~/.centithreader directory outside the repo."
        )
    except ValueError as exc:
        if "Refusing to store" in str(exc):
            raise

    state_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(state_dir, 0o700)
    except OSError:
        pass
    return state_dir


class LocalCache:
    """SQLite cache storing synced 1-on-1 messages so incremental syncs take ~1-2 seconds."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.conn = sqlite3.connect(str(db_path))
        self.conn.row_factory = sqlite3.Row
        try:
            os.chmod(db_path, 0o600)
        except OSError:
            pass
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS seen_gmail_ids (
                gmail_id TEXT PRIMARY KEY,
                kept INTEGER NOT NULL,
                synced_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                gmail_id TEXT PRIMARY KEY,
                rfc_msg_id TEXT,
                thread_id TEXT NOT NULL,
                sender_canon TEXT NOT NULL,
                sender_name TEXT NOT NULL,
                sender_email TEXT NOT NULL,
                partner_canon TEXT NOT NULL,
                subject_raw TEXT NOT NULL,
                subject_clean TEXT NOT NULL,
                ts INTEGER NOT NULL,
                date_iso TEXT NOT NULL,
                body TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_messages_partner ON messages(partner_canon);
            CREATE INDEX IF NOT EXISTS idx_messages_thread ON messages(thread_id, ts);

            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def get_meta(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.conn.commit()

    def get_seen_gmail_ids(self) -> set[str]:
        rows = self.conn.execute("SELECT gmail_id FROM seen_gmail_ids").fetchall()
        return {r["gmail_id"] for r in rows}

    def mark_seen(self, gmail_id: str, kept: bool) -> None:
        now = int(dt.datetime.now(dt.timezone.utc).timestamp())
        self.conn.execute(
            "INSERT OR REPLACE INTO seen_gmail_ids(gmail_id, kept, synced_at) VALUES(?, ?, ?)",
            (gmail_id, 1 if kept else 0, now),
        )

    def upsert_message(
        self,
        *,
        gmail_id: str,
        rfc_msg_id: str,
        thread_id: str,
        sender_canon: str,
        sender_name: str,
        sender_email: str,
        partner_canon: str,
        subject_raw: str,
        ts: int,
        date_iso: str,
        body: str,
    ) -> None:
        self.conn.execute(
            """
            INSERT OR REPLACE INTO messages(
                gmail_id, rfc_msg_id, thread_id, sender_canon, sender_name, sender_email,
                partner_canon, subject_raw, subject_clean, ts, date_iso, body
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                gmail_id,
                rfc_msg_id,
                thread_id,
                sender_canon,
                sender_name,
                sender_email,
                partner_canon,
                subject_raw,
                clean_subject(subject_raw),
                ts,
                date_iso,
                body,
            ),
        )
        self.mark_seen(gmail_id, True)

    def commit(self) -> None:
        self.conn.commit()

    def build_archive(
        self,
        *,
        my_email: str,
        friend_email: str,
        my_name_override: str | None = None,
        friend_name_override: str | None = None,
    ) -> dict[str, Any]:
        """Assemble the chronological thread & message archive ready for encryption."""
        canon_me = canonical_email(my_email)
        canon_friend = canonical_email(friend_email)

        rows = self.conn.execute(
            """
            SELECT * FROM messages
            WHERE partner_canon = ?
            ORDER BY ts ASC, gmail_id ASC
            """,
            (canon_friend,),
        ).fetchall()

        my_names: Counter[str] = Counter()
        friend_names: Counter[str] = Counter()
        seen_rfc_ids: set[str] = set()
        threads_map: dict[str, list[sqlite3.Row]] = defaultdict(list)

        for r in rows:
            rfc_id = (r["rfc_msg_id"] or "").strip()
            if rfc_id:
                if rfc_id in seen_rfc_ids:
                    continue
                seen_rfc_ids.add(rfc_id)

            body = (r["body"] or "").strip()
            if not body:
                continue

            s_name = (r["sender_name"] or "").strip()
            if s_name and "@" not in s_name:
                if r["sender_canon"] == canon_me:
                    my_names[s_name] += 1
                elif r["sender_canon"] == canon_friend:
                    friend_names[s_name] += 1

            threads_map[r["thread_id"]].append(r)

        def pick_display_name(counter: Counter[str], fallback_email: str, override: str | None) -> str:
            if override and override.strip():
                return override.strip()
            if counter:
                # Prefer first name or most frequent clean display name
                return counter.most_common(1)[0][0]
            return fallback_email.split("@", 1)[0].capitalize()

        my_display = pick_display_name(my_names, my_email, my_name_override)
        friend_display = pick_display_name(friend_names, friend_email, friend_name_override)

        raw_threads: list[dict[str, Any]] = []
        for tid, t_rows in threads_map.items():
            t_rows_sorted = sorted(t_rows, key=lambda x: (int(x["ts"]), x["gmail_id"]))
            first = t_rows_sorted[0]
            last = t_rows_sorted[-1]
            subject = first["subject_clean"] or "(No subject)"
            for cand in t_rows_sorted:
                if cand["subject_clean"] and cand["subject_clean"] != "(No subject)":
                    subject = cand["subject_clean"]
                    break

            msgs = []
            for idx, m in enumerate(t_rows_sorted, start=1):
                role = "me" if m["sender_canon"] == canon_me else "friend"
                msgs.append(
                    {
                        "id": m["gmail_id"],
                        "idx": idx,
                        "from": role,
                        "ts": int(m["ts"]),
                        "dateIso": m["date_iso"],
                        "body": m["body"],
                    }
                )

            raw_threads.append(
                {
                    "id": tid,
                    "subject": subject,
                    "startTs": int(first["ts"]),
                    "endTs": int(last["ts"]),
                    "messages": msgs,
                }
            )

        raw_threads.sort(key=lambda t: (t["startTs"], t["endTs"], t["id"]))
        total_msgs = 0
        for num, t in enumerate(raw_threads, start=1):
            t["num"] = num
            total_msgs += len(t["messages"])

        first_ts = raw_threads[0]["startTs"] if raw_threads else None
        last_ts = max((t["endTs"] for t in raw_threads), default=None)

        return {
            "version": 1,
            "generatedAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "participants": {
                "me": {"name": my_display, "email": my_email.strip()},
                "friend": {"name": friend_display, "email": friend_email.strip()},
            },
            "stats": {
                "threadCount": len(raw_threads),
                "messageCount": total_msgs,
                "firstTs": first_ts,
                "lastTs": last_ts,
            },
            "threads": raw_threads,
        }

    def seed_from_archive(self, archive: dict[str, Any]) -> int:
        """Pre-populate cache from an already-decrypted `archive.enc` (skips demo archives).

        Enables stateless incremental sync in Google Colab with zero Google Drive permissions!
        """
        if archive.get("demo"):
            return 0

        participants = archive.get("participants") or {}
        me = participants.get("me") or {}
        friend = participants.get("friend") or {}
        my_email = (me.get("email") or "").strip()
        friend_email = (friend.get("email") or "").strip()
        if not my_email or not friend_email:
            return 0

        canon_me = canonical_email(my_email)
        canon_friend = canonical_email(friend_email)
        my_name = (me.get("name") or "").strip()
        friend_name = (friend.get("name") or "").strip()

        self.set_meta("my_email", my_email)
        self.set_meta("friend_email", friend_email)
        if my_name:
            self.set_meta("my_name", my_name)
        if friend_name:
            self.set_meta("friend_name", friend_name)

        seeded = 0
        for thread in archive.get("threads") or []:
            tid = str(thread.get("id") or "")
            subject = str(thread.get("subject") or "")
            for msg in thread.get("messages") or []:
                mid = str(msg.get("id") or "")
                if not mid or not tid:
                    continue
                is_me = msg.get("from") == "me"
                self.upsert_message(
                    gmail_id=mid,
                    rfc_msg_id="",
                    thread_id=tid,
                    sender_canon=canon_me if is_me else canon_friend,
                    sender_name=my_name if is_me else friend_name,
                    sender_email=my_email if is_me else friend_email,
                    partner_canon=canon_friend,
                    subject_raw=subject,
                    ts=int(msg.get("ts") or 0),
                    date_iso=str(msg.get("dateIso") or ""),
                    body=str(msg.get("body") or ""),
                )
                seeded += 1

        self.commit()
        return seeded

