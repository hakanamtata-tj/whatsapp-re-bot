import sqlite3
import json
from datetime import datetime
from pathlib import Path
from config import LEADS_DB
import uuid

DB_PATH = Path(LEADS_DB)

def get_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    _ensure_schema(conn)
    return conn

def _ensure_schema(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS leads (
            id TEXT PRIMARY KEY,
            phone TEXT NOT NULL,
            name TEXT DEFAULT '',
            broker_num TEXT DEFAULT '',
            status TEXT DEFAULT 'QUALIFYING',
            purpose TEXT,
            budget TEXT,
            bhk TEXT,
            location_pref TEXT,
            timeline TEXT,
            source TEXT,
            previous_reqs TEXT DEFAULT '[]',
            history TEXT DEFAULT '[]',
            created_at TEXT,
            last_msg_at TEXT
        )
    """)
    for col in ["previous_reqs", "purpose", "source"]:
        try:
            conn.execute(f"ALTER TABLE leads ADD COLUMN {col} TEXT")
        except sqlite3.OperationalError:
            pass
    conn.commit()

def get_or_create_lead(phone: str, name: str, broker_num: str) -> dict:
    conn = get_db()
    row = conn.execute("SELECT * FROM leads WHERE phone = ?", (phone,)).fetchone()
    if row:
        return dict(row)
    now = datetime.utcnow().isoformat()
    lead = {
        "id": str(uuid.uuid4()),
        "phone": phone,
        "name": name,
        "broker_num": broker_num,
        "status": "QUALIFYING",
        "purpose": None,
        "budget": None,
        "bhk": None,
        "location_pref": None,
        "timeline": None,
        "source": None,
        "previous_reqs": "[]",
        "history": "[]",
        "created_at": now,
        "last_msg_at": now,
    }
    conn.execute("""
        INSERT INTO leads (id, phone, name, broker_num, status, purpose, budget, bhk, location_pref, timeline, source, previous_reqs, history, created_at, last_msg_at)
        VALUES (:id, :phone, :name, :broker_num, :status, :purpose, :budget, :bhk, :location_pref, :timeline, :source, :previous_reqs, :history, :created_at, :last_msg_at)
    """, lead)
    conn.commit()
    conn.close()
    return lead

def update_lead(phone: str, updates: dict):
    conn = get_db()
    updates["last_msg_at"] = datetime.utcnow().isoformat()
    fields = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [phone]
    conn.execute(f"UPDATE leads SET {fields} WHERE phone = ?", values)
    conn.commit()
    conn.close()

def get_all_leads() -> list:
    conn = get_db()
    rows = conn.execute("SELECT * FROM leads ORDER BY last_msg_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_leads_by_status(status: str) -> list:
    conn = get_db()
    rows = conn.execute("SELECT * FROM leads WHERE status = ?", (status,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def add_to_history(phone: str, role: str, content: str):
    conn = get_db()
    row = conn.execute("SELECT history FROM leads WHERE phone = ?", (phone,)).fetchone()
    if not row:
        conn.close()
        return
    history = json.loads(row["history"])
    history.append({"role": role, "content": content})
    conn.execute("UPDATE leads SET history = ?, last_msg_at = ? WHERE phone = ?",
                 (json.dumps(history), datetime.utcnow().isoformat(), phone))
    conn.commit()
    conn.close()

def get_leads_for_followup(since_hours: int) -> list:
    """Get WARM leads whose last_msg_at matches follow-up windows."""
    from datetime import timedelta
    conn = get_db()
    cutoff = (datetime.utcnow() - timedelta(hours=since_hours)).isoformat()
    window_start = (datetime.utcnow() - timedelta(hours=since_hours + 2)).isoformat()
    rows = conn.execute(
        "SELECT * FROM leads WHERE status = 'WARM' AND last_msg_at >= ? AND last_msg_at <= ?",
        (window_start, cutoff)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
