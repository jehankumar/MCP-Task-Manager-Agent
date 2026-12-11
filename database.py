"""SQLite persistence layer."""
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime

DB_PATH = os.environ.get("TASKS_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "tasks.db"))

SCHEMA = """CREATE TABLE IF NOT EXISTS tasks(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    due_date TEXT,
    priority TEXT NOT NULL DEFAULT 'medium',
    status TEXT NOT NULL DEFAULT 'todo')"""


@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute(SCHEMA)
    # Repair rows from older databases (e.g. status 'pending' -> 'todo').
    c.execute("UPDATE tasks SET status='todo' WHERE status NOT IN ('todo','in_progress','done')")
    c.execute("UPDATE tasks SET priority='medium' WHERE priority NOT IN ('low','medium','high')")
    try:
        yield c
        c.commit()
    finally:
        c.close()


def check_date(value):
    if value is not None:
        try:
            datetime.strptime(value, "%Y-%m-%d")
        except ValueError:
            raise ValueError(f"Invalid date '{value}'. Use a real date as YYYY-MM-DD.")


def create_task(title, description, due_date, priority):
    check_date(due_date)
    with conn() as c:
        cur = c.execute("INSERT INTO tasks(title,description,due_date,priority,status) VALUES(?,?,?,?,'todo')",
                        (title, description, due_date, priority))
        return dict(c.execute("SELECT * FROM tasks WHERE id=?", (cur.lastrowid,)).fetchone())


def list_tasks(status=None, priority=None, overdue_only=False, due_on=None, limit=100):
    check_date(due_on)
    q, args = "SELECT * FROM tasks WHERE 1=1", []
    if status:
        q += " AND status=?"; args.append(status)
    if priority:
        q += " AND priority=?"; args.append(priority)
    if overdue_only:
        q += " AND due_date IS NOT NULL AND due_date<? AND status!='done'"; args.append(date.today().isoformat())
    if due_on:
        q += " AND due_date=?"; args.append(due_on)
    q += " ORDER BY due_date IS NULL, due_date, id LIMIT ?"; args.append(limit)
    with conn() as c:
        return [dict(r) for r in c.execute(q, args)]


def update_task(task_id, **fields):
    fields = {k: v for k, v in fields.items() if v is not None}
    if not fields:
        raise ValueError("No fields to update.")
    check_date(fields.get("due_date"))
    with conn() as c:
        cur = c.execute(f"UPDATE tasks SET {', '.join(k + '=?' for k in fields)} WHERE id=?",
                        [*fields.values(), task_id])
        if cur.rowcount == 0:
            raise ValueError(f"Task {task_id} not found.")
        return dict(c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())


def delete_task(task_id):
    with conn() as c:
        if c.execute("DELETE FROM tasks WHERE id=?", (task_id,)).rowcount == 0:
            raise ValueError(f"Task {task_id} not found.")
    return {"deleted": task_id}