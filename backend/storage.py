import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable


ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT_DIR / "data"
DB_PATH = DATA_DIR / "study_planner.db"


def _as_iso(value: date | datetime | str) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


@contextmanager
def get_conn():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS planner_settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                available_hours_per_day REAL NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS subjects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                deadline TEXT NOT NULL,
                difficulty INTEGER NOT NULL,
                total_hours REAL NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL,
                task_date TEXT NOT NULL,
                planned_hours REAL NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending', 'completed', 'missed')),
                title TEXT NOT NULL,
                priority REAL NOT NULL,
                completed_at TEXT,
                FOREIGN KEY(subject_id) REFERENCES subjects(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_tasks_date ON tasks(task_date);
            CREATE INDEX IF NOT EXISTS idx_tasks_subject ON tasks(subject_id);

            CREATE TABLE IF NOT EXISTS quizzes (
                quiz_id TEXT PRIMARY KEY,
                subject TEXT NOT NULL,
                topic TEXT NOT NULL,
                questions_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS quiz_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                quiz_id TEXT NOT NULL,
                subject TEXT NOT NULL,
                topic TEXT NOT NULL,
                answers_json TEXT NOT NULL,
                score REAL NOT NULL,
                max_score INTEGER NOT NULL,
                percentage REAL NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS material_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                source_type TEXT NOT NULL,
                source_filename TEXT,
                raw_text TEXT NOT NULL,
                cleaned_text TEXT NOT NULL,
                summary TEXT NOT NULL,
                key_concepts_json TEXT NOT NULL,
                definitions_json TEXT NOT NULL,
                important_points_json TEXT NOT NULL,
                estimated_reading_minutes INTEGER NOT NULL,
                deadline TEXT NOT NULL,
                available_hours_per_day REAL NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS material_topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                material_id INTEGER NOT NULL,
                topic_order INTEGER NOT NULL,
                title TEXT NOT NULL,
                short_summary TEXT NOT NULL,
                word_count INTEGER NOT NULL,
                complexity REAL NOT NULL,
                estimated_hours REAL NOT NULL,
                FOREIGN KEY(material_id) REFERENCES material_sessions(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_material_topics_material ON material_topics(material_id);

            CREATE TABLE IF NOT EXISTS material_schedule_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                material_id INTEGER NOT NULL,
                topic_id INTEGER NOT NULL,
                task_date TEXT NOT NULL,
                planned_hours REAL NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending', 'completed', 'missed')),
                priority REAL NOT NULL,
                completed_at TEXT,
                FOREIGN KEY(material_id) REFERENCES material_sessions(id) ON DELETE CASCADE,
                FOREIGN KEY(topic_id) REFERENCES material_topics(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_material_tasks_date ON material_schedule_tasks(task_date);
            CREATE INDEX IF NOT EXISTS idx_material_tasks_material ON material_schedule_tasks(material_id);
            """
        )


def get_settings() -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT available_hours_per_day, updated_at FROM planner_settings WHERE id = 1").fetchone()
        if not row:
            return None
        return dict(row)


def set_settings(available_hours_per_day: float) -> None:
    now = datetime.utcnow().isoformat()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO planner_settings (id, available_hours_per_day, updated_at)
            VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET available_hours_per_day = excluded.available_hours_per_day, updated_at = excluded.updated_at
            """,
            (available_hours_per_day, now),
        )


def replace_subjects(subjects: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    created_at = datetime.utcnow().isoformat()
    with get_conn() as conn:
        conn.execute("DELETE FROM tasks")
        conn.execute("DELETE FROM subjects")
        for subject in subjects:
            conn.execute(
                """
                INSERT INTO subjects (name, deadline, difficulty, total_hours, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    subject["name"],
                    _as_iso(subject["deadline"]),
                    int(subject["difficulty"]),
                    float(subject["total_hours"]),
                    created_at,
                ),
            )
        rows = conn.execute(
            "SELECT id, name, deadline, difficulty, total_hours FROM subjects ORDER BY deadline ASC, id ASC"
        ).fetchall()
    return [dict(row) for row in rows]


def list_subjects() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, name, deadline, difficulty, total_hours FROM subjects ORDER BY deadline ASC, id ASC"
        ).fetchall()
    return [dict(row) for row in rows]


def insert_tasks(tasks: Iterable[dict[str, Any]]) -> None:
    with get_conn() as conn:
        for task in tasks:
            conn.execute(
                """
                INSERT INTO tasks (subject_id, task_date, planned_hours, status, title, priority)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    int(task["subject_id"]),
                    _as_iso(task["task_date"]),
                    float(task["planned_hours"]),
                    task.get("status", "pending"),
                    task.get("title", "Study Session"),
                    float(task.get("priority", 0.0)),
                ),
            )


def delete_pending_tasks_on_or_after(start_date: date) -> None:
    with get_conn() as conn:
        conn.execute(
            "DELETE FROM tasks WHERE task_date >= ? AND status = 'pending'",
            (_as_iso(start_date),),
        )


def list_tasks(start_date: date | None = None, end_date: date | None = None) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if start_date:
        clauses.append("t.task_date >= ?")
        params.append(_as_iso(start_date))
    if end_date:
        clauses.append("t.task_date <= ?")
        params.append(_as_iso(end_date))
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT t.id, t.subject_id, s.name AS subject_name, t.task_date, t.planned_hours, t.status, t.title, t.priority
            FROM tasks t
            JOIN subjects s ON s.id = t.subject_id
            {where}
            ORDER BY t.task_date ASC, t.priority DESC, t.id ASC
            """,
            tuple(params),
        ).fetchall()
    return [dict(row) for row in rows]


def get_task(task_id: int) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return dict(row) if row else None


def set_task_status(task_id: int, status: str) -> None:
    completed_at = datetime.utcnow().isoformat() if status == "completed" else None
    with get_conn() as conn:
        conn.execute(
            "UPDATE tasks SET status = ?, completed_at = ? WHERE id = ?",
            (status, completed_at, task_id),
        )


def auto_mark_missed(before_date: date) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            """
            UPDATE tasks
            SET status = 'missed'
            WHERE task_date < ? AND status = 'pending'
            """,
            (_as_iso(before_date),),
        )
    return cur.rowcount


def completed_hours_by_subject() -> dict[int, float]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT subject_id, COALESCE(SUM(planned_hours), 0) AS completed_hours
            FROM tasks
            WHERE status = 'completed'
            GROUP BY subject_id
            """
        ).fetchall()
    return {int(r["subject_id"]): float(r["completed_hours"]) for r in rows}


def pending_hours_by_subject(from_date: date | None = None) -> dict[int, float]:
    params: tuple[Any, ...] = ()
    where = "status = 'pending'"
    if from_date:
        where += " AND task_date >= ?"
        params = (_as_iso(from_date),)
    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT subject_id, COALESCE(SUM(planned_hours), 0) AS pending_hours
            FROM tasks
            WHERE {where}
            GROUP BY subject_id
            """,
            params,
        ).fetchall()
    return {int(r["subject_id"]): float(r["pending_hours"]) for r in rows}


def save_quiz(quiz_id: str, subject: str, topic: str, questions: list[dict[str, Any]]) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO quizzes (quiz_id, subject, topic, questions_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                quiz_id,
                subject,
                topic,
                json.dumps(questions),
                datetime.utcnow().isoformat(),
            ),
        )


def get_quiz(quiz_id: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM quizzes WHERE quiz_id = ?", (quiz_id,)).fetchone()
    if not row:
        return None
    payload = dict(row)
    payload["questions"] = json.loads(payload.pop("questions_json"))
    return payload


def save_quiz_attempt(
    quiz_id: str,
    subject: str,
    topic: str,
    answers: list[str],
    score: float,
    max_score: int,
    percentage: float,
) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO quiz_attempts (quiz_id, subject, topic, answers_json, score, max_score, percentage, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                quiz_id,
                subject,
                topic,
                json.dumps(answers),
                score,
                max_score,
                percentage,
                datetime.utcnow().isoformat(),
            ),
        )


def quiz_history(limit: int = 50) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, quiz_id, subject, topic, score, max_score, percentage, created_at
            FROM quiz_attempts
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def completed_study_dates() -> list[str]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT task_date
            FROM tasks
            WHERE status = 'completed'
            ORDER BY task_date DESC
            """
        ).fetchall()
    return [str(row["task_date"]) for row in rows]


def create_material_session(payload: dict[str, Any]) -> int:
    now = datetime.utcnow().isoformat()
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO material_sessions (
                name, source_type, source_filename, raw_text, cleaned_text, summary,
                key_concepts_json, definitions_json, important_points_json,
                estimated_reading_minutes, deadline, available_hours_per_day, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload["name"],
                payload["source_type"],
                payload.get("source_filename"),
                payload["raw_text"],
                payload["cleaned_text"],
                payload["summary"],
                json.dumps(payload.get("key_concepts", [])),
                json.dumps(payload.get("definitions", [])),
                json.dumps(payload.get("important_points", [])),
                int(payload.get("estimated_reading_minutes", 1)),
                _as_iso(payload["deadline"]),
                float(payload["available_hours_per_day"]),
                now,
                now,
            ),
        )
    return int(cur.lastrowid)


def update_material_session_settings(material_id: int, deadline: date | None, available_hours_per_day: float | None) -> None:
    fields = []
    params: list[Any] = []
    if deadline:
        fields.append("deadline = ?")
        params.append(_as_iso(deadline))
    if available_hours_per_day is not None:
        fields.append("available_hours_per_day = ?")
        params.append(float(available_hours_per_day))
    if not fields:
        return
    fields.append("updated_at = ?")
    params.append(datetime.utcnow().isoformat())
    params.append(material_id)
    with get_conn() as conn:
        conn.execute(f"UPDATE material_sessions SET {', '.join(fields)} WHERE id = ?", tuple(params))


def get_material_session(material_id: int) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT ms.*,
                   COALESCE((SELECT SUM(estimated_hours) FROM material_topics mt WHERE mt.material_id = ms.id), 0) AS total_estimated_hours
            FROM material_sessions ms
            WHERE ms.id = ?
            """,
            (material_id,),
        ).fetchone()
    if not row:
        return None
    payload = dict(row)
    payload["key_concepts"] = json.loads(payload.pop("key_concepts_json"))
    payload["definitions"] = json.loads(payload.pop("definitions_json"))
    payload["important_points"] = json.loads(payload.pop("important_points_json"))
    return payload


def list_material_sessions() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT ms.id, ms.name, ms.source_type, ms.deadline, ms.available_hours_per_day, ms.created_at,
                   COALESCE((SELECT SUM(estimated_hours) FROM material_topics mt WHERE mt.material_id = ms.id), 0) AS total_estimated_hours
            FROM material_sessions ms
            ORDER BY ms.created_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def replace_material_topics(material_id: int, topics: list[dict[str, Any]], clear_tasks: bool = True) -> list[dict[str, Any]]:
    with get_conn() as conn:
        if clear_tasks:
            conn.execute("DELETE FROM material_schedule_tasks WHERE material_id = ?", (material_id,))
        conn.execute("DELETE FROM material_topics WHERE material_id = ?", (material_id,))
        for idx, topic in enumerate(topics, start=1):
            conn.execute(
                """
                INSERT INTO material_topics (
                    material_id, topic_order, title, short_summary, word_count, complexity, estimated_hours
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    material_id,
                    idx,
                    topic["title"],
                    topic["short_summary"],
                    int(topic["word_count"]),
                    float(topic["complexity"]),
                    float(topic["estimated_hours"]),
                ),
            )
        rows = conn.execute(
            """
            SELECT id, material_id, topic_order, title, short_summary, word_count, complexity, estimated_hours
            FROM material_topics
            WHERE material_id = ?
            ORDER BY topic_order ASC, id ASC
            """,
            (material_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def list_material_topics(material_id: int) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, material_id, topic_order, title, short_summary, word_count, complexity, estimated_hours
            FROM material_topics
            WHERE material_id = ?
            ORDER BY topic_order ASC, id ASC
            """,
            (material_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def insert_material_schedule_tasks(material_id: int, tasks: Iterable[dict[str, Any]]) -> None:
    with get_conn() as conn:
        for task in tasks:
            conn.execute(
                """
                INSERT INTO material_schedule_tasks (material_id, topic_id, task_date, planned_hours, status, priority)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    material_id,
                    int(task["topic_id"]),
                    _as_iso(task["task_date"]),
                    float(task["planned_hours"]),
                    task.get("status", "pending"),
                    float(task.get("priority", 0.0)),
                ),
            )


def delete_pending_material_tasks_on_or_after(material_id: int, start_date: date) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            DELETE FROM material_schedule_tasks
            WHERE material_id = ? AND task_date >= ? AND status = 'pending'
            """,
            (material_id, _as_iso(start_date)),
        )


def delete_all_material_tasks(material_id: int) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM material_schedule_tasks WHERE material_id = ?", (material_id,))


def list_material_tasks(
    material_id: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[dict[str, Any]]:
    clauses = []
    params: list[Any] = []
    if material_id is not None:
        clauses.append("mst.material_id = ?")
        params.append(int(material_id))
    if start_date:
        clauses.append("mst.task_date >= ?")
        params.append(_as_iso(start_date))
    if end_date:
        clauses.append("mst.task_date <= ?")
        params.append(_as_iso(end_date))
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with get_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT
                mst.id, mst.material_id, mst.topic_id, mst.task_date, mst.planned_hours,
                mst.status, mst.priority, mt.title AS topic_title, ms.name AS material_name, ms.deadline
            FROM material_schedule_tasks mst
            JOIN material_topics mt ON mt.id = mst.topic_id
            JOIN material_sessions ms ON ms.id = mst.material_id
            {where}
            ORDER BY mst.task_date ASC, mst.priority DESC, mst.id ASC
            """,
            tuple(params),
        ).fetchall()
    return [dict(row) for row in rows]


def get_material_task(task_id: int) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT mst.*, mt.title AS topic_title, ms.name AS material_name
            FROM material_schedule_tasks mst
            JOIN material_topics mt ON mt.id = mst.topic_id
            JOIN material_sessions ms ON ms.id = mst.material_id
            WHERE mst.id = ?
            """,
            (task_id,),
        ).fetchone()
    return dict(row) if row else None


def set_material_task_status(task_id: int, status: str) -> None:
    completed_at = datetime.utcnow().isoformat() if status == "completed" else None
    with get_conn() as conn:
        conn.execute(
            "UPDATE material_schedule_tasks SET status = ?, completed_at = ? WHERE id = ?",
            (status, completed_at, task_id),
        )


def auto_mark_missed_material_tasks(before_date: date) -> list[int]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT material_id
            FROM material_schedule_tasks
            WHERE task_date < ? AND status = 'pending'
            """,
            (_as_iso(before_date),),
        ).fetchall()
        conn.execute(
            """
            UPDATE material_schedule_tasks
            SET status = 'missed'
            WHERE task_date < ? AND status = 'pending'
            """,
            (_as_iso(before_date),),
        )
    return [int(r["material_id"]) for r in rows]


def mark_missed_material_tasks_for_material(material_id: int, before_date: date) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            """
            UPDATE material_schedule_tasks
            SET status = 'missed'
            WHERE material_id = ? AND task_date < ? AND status = 'pending'
            """,
            (material_id, _as_iso(before_date)),
        )
    return cur.rowcount


def topic_completed_hours(material_id: int) -> dict[int, float]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT topic_id, COALESCE(SUM(planned_hours), 0) AS completed_hours
            FROM material_schedule_tasks
            WHERE material_id = ? AND status = 'completed'
            GROUP BY topic_id
            """,
            (material_id,),
        ).fetchall()
    return {int(r["topic_id"]): float(r["completed_hours"]) for r in rows}


def material_progress_items() -> list[dict[str, Any]]:
    sessions = list_material_sessions()
    with get_conn() as conn:
        completed_rows = conn.execute(
            """
            SELECT material_id, COALESCE(SUM(planned_hours), 0) AS completed_hours
            FROM material_schedule_tasks
            WHERE status = 'completed'
            GROUP BY material_id
            """
        ).fetchall()
    completed_map = {int(r["material_id"]): float(r["completed_hours"]) for r in completed_rows}

    items = []
    for session in sessions:
        total = float(session["total_estimated_hours"] or 0)
        completed = round(completed_map.get(int(session["id"]), 0.0), 2)
        pending = max(0.0, round(total - completed, 2))
        pct = round((completed / total) * 100, 2) if total else 0.0
        items.append(
            {
                "material_id": int(session["id"]),
                "material_name": session["name"],
                "completed_hours": completed,
                "pending_hours": pending,
                "completion_pct": pct,
                "deadline": session["deadline"],
            }
        )
    return items
