from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fpdf import FPDF

from .quiz_engine import evaluate_quiz, generate_quiz
from .scheduler import estimate_total_hours, generate_schedule
from .schemas import (
    NotificationOut,
    PlannerConfigRequest,
    ProgressSubjectOut,
    ProgressSummaryOut,
    QuizGenerateRequest,
    QuizGenerateResponse,
    QuizSubmitRequest,
    QuizSubmitResponse,
    SubjectOut,
    TaskOut,
    TaskStatusUpdateRequest,
)
from .storage import (
    auto_mark_missed,
    completed_hours_by_subject,
    completed_study_dates,
    delete_pending_tasks_on_or_after,
    get_quiz,
    get_settings,
    get_task,
    init_db,
    insert_tasks,
    list_subjects,
    list_tasks,
    pending_hours_by_subject,
    quiz_history,
    replace_subjects,
    save_quiz,
    save_quiz_attempt,
    set_settings,
    set_task_status,
)


ROOT_DIR = Path(__file__).resolve().parents[1]
EXPORT_DIR = ROOT_DIR / "data" / "exports"

app = FastAPI(title="AI Study Planner API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup() -> None:
    init_db()
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)


def _coerce_subjects(rows: list[dict[str, Any]]) -> list[SubjectOut]:
    subjects: list[SubjectOut] = []
    for row in rows:
        subjects.append(
            SubjectOut(
                id=int(row["id"]),
                name=row["name"],
                deadline=date.fromisoformat(str(row["deadline"])),
                difficulty=int(row["difficulty"]),
                total_hours=float(row["total_hours"]),
            )
        )
    return subjects


def _coerce_tasks(rows: list[dict[str, Any]]) -> list[TaskOut]:
    tasks: list[TaskOut] = []
    for row in rows:
        tasks.append(
            TaskOut(
                id=int(row["id"]),
                subject_id=int(row["subject_id"]),
                subject_name=row["subject_name"],
                task_date=date.fromisoformat(str(row["task_date"])),
                planned_hours=float(row["planned_hours"]),
                status=row["status"],
                title=row["title"],
                priority=float(row["priority"]),
            )
        )
    return tasks


def _compute_streak_days() -> int:
    done_dates = {date.fromisoformat(d) for d in completed_study_dates()}
    if not done_dates:
        return 0
    streak = 0
    cursor = date.today()
    while cursor in done_dates:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def _regenerate_schedule(from_day: date) -> int:
    settings = get_settings()
    if not settings:
        raise HTTPException(status_code=400, detail="Planner settings missing. Configure planner first.")

    subjects = list_subjects()
    if not subjects:
        return 0

    delete_pending_tasks_on_or_after(from_day)
    completed_map = completed_hours_by_subject()
    new_tasks = generate_schedule(
        subjects=subjects,
        available_hours_per_day=float(settings["available_hours_per_day"]),
        start_date=from_day,
        completed_hours_map=completed_map,
    )
    insert_tasks(new_tasks)
    return len(new_tasks)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "timestamp": datetime.utcnow().isoformat()}


@app.post("/planner/configure")
def configure_planner(payload: PlannerConfigRequest) -> dict[str, Any]:
    today = date.today()
    normalized = []
    for subject in payload.subjects:
        if subject.deadline < today:
            raise HTTPException(status_code=400, detail=f"Deadline for '{subject.name}' is in the past.")
        days_until = (subject.deadline - today).days
        total_hours = subject.estimated_hours or estimate_total_hours(subject.difficulty, days_until)
        normalized.append(
            {
                "name": subject.name.strip(),
                "deadline": subject.deadline,
                "difficulty": subject.difficulty,
                "total_hours": float(total_hours),
            }
        )

    set_settings(payload.available_hours_per_day)
    subjects = replace_subjects(normalized)

    tasks = generate_schedule(
        subjects=subjects,
        available_hours_per_day=payload.available_hours_per_day,
        start_date=today,
        completed_hours_map={},
    )
    insert_tasks(tasks)

    return {
        "message": "Planner configured and schedule generated.",
        "subjects_count": len(subjects),
        "tasks_generated": len(tasks),
        "subjects": _coerce_subjects(subjects),
    }


@app.get("/subjects", response_model=list[SubjectOut])
def get_subjects() -> list[SubjectOut]:
    return _coerce_subjects(list_subjects())


@app.get("/tasks", response_model=list[TaskOut])
def get_tasks(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
) -> list[TaskOut]:
    return _coerce_tasks(list_tasks(start_date=start_date, end_date=end_date))


@app.post("/scheduler/regenerate")
def regenerate_schedule() -> dict[str, Any]:
    generated = _regenerate_schedule(date.today())
    return {"message": "Schedule regenerated.", "tasks_generated": generated}


@app.patch("/tasks/{task_id}/status")
def update_task_status(task_id: int, payload: TaskStatusUpdateRequest) -> dict[str, Any]:
    task = get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")

    set_task_status(task_id, payload.status)
    generated = 0
    if payload.status == "missed":
        generated = _regenerate_schedule(date.today())

    return {
        "message": "Task status updated.",
        "task_id": task_id,
        "status": payload.status,
        "tasks_regenerated": generated,
    }


@app.post("/scheduler/auto-adjust")
def auto_adjust_schedule() -> dict[str, Any]:
    marked = auto_mark_missed(date.today())
    regenerated = 0
    if marked > 0:
        regenerated = _regenerate_schedule(date.today())
    return {
        "message": "Auto-adjust complete.",
        "tasks_marked_missed": marked,
        "tasks_regenerated": regenerated,
    }


@app.get("/progress", response_model=ProgressSummaryOut)
def progress_summary() -> ProgressSummaryOut:
    subjects = list_subjects()
    completed_map = completed_hours_by_subject()

    progress_subjects: list[ProgressSubjectOut] = []
    total_completed = 0.0
    total_planned = 0.0

    for subject in subjects:
        sid = int(subject["id"])
        total_hours = float(subject["total_hours"])
        completed = round(completed_map.get(sid, 0.0), 2)
        pending = max(0.0, round(total_hours - completed, 2))
        completion_pct = round((completed / total_hours) * 100, 2) if total_hours else 0.0

        progress_subjects.append(
            ProgressSubjectOut(
                subject_id=sid,
                subject_name=subject["name"],
                completed_hours=completed,
                pending_hours=pending,
                total_hours=total_hours,
                completion_pct=completion_pct,
                deadline=date.fromisoformat(str(subject["deadline"])),
            )
        )
        total_completed += completed
        total_planned += total_hours

    overall_pct = round((total_completed / total_planned) * 100, 2) if total_planned else 0.0
    return ProgressSummaryOut(
        overall_completion_pct=overall_pct,
        streak_days=_compute_streak_days(),
        subjects=progress_subjects,
    )


@app.get("/notifications", response_model=list[NotificationOut])
def notifications() -> list[NotificationOut]:
    messages: list[NotificationOut] = []
    today = date.today()

    marked = auto_mark_missed(today)
    if marked > 0:
        regenerated = _regenerate_schedule(today)
        messages.append(
            NotificationOut(
                level="warning",
                message=f"{marked} missed task(s) were auto-rescheduled. {regenerated} new tasks generated.",
            )
        )

    subjects = list_subjects()
    completed_map = completed_hours_by_subject()
    for subject in subjects:
        sid = int(subject["id"])
        deadline = date.fromisoformat(str(subject["deadline"]))
        days_left = (deadline - today).days
        remaining = max(0.0, float(subject["total_hours"]) - completed_map.get(sid, 0.0))
        if 0 <= days_left <= 3 and remaining > 0:
            messages.append(
                NotificationOut(
                    level="warning",
                    message=f"Deadline approaching for {subject['name']} in {days_left} day(s). Remaining study: {remaining:.1f}h.",
                )
            )
        if days_left < 0 and remaining > 0:
            messages.append(
                NotificationOut(
                    level="error",
                    message=f"{subject['name']} deadline has passed with {remaining:.1f}h pending.",
                )
            )

    today_tasks = [t for t in list_tasks(start_date=today, end_date=today) if t["status"] == "pending"]
    if today_tasks:
        pending_hours = sum(float(t["planned_hours"]) for t in today_tasks)
        messages.append(
            NotificationOut(
                level="info",
                message=f"Daily reminder: {len(today_tasks)} pending task(s) today, total {pending_hours:.1f}h.",
            )
        )
    else:
        messages.append(NotificationOut(level="info", message="Daily reminder: no pending tasks for today."))

    upcoming_pending = [
        t for t in list_tasks(start_date=today, end_date=today + timedelta(days=2)) if t["status"] == "pending"
    ]
    if upcoming_pending:
        messages.append(
            NotificationOut(
                level="info",
                message=f"{len(upcoming_pending)} pending task(s) due in the next 3 days.",
            )
        )

    return messages


@app.post("/quiz/generate", response_model=QuizGenerateResponse)
def quiz_generate(payload: QuizGenerateRequest) -> QuizGenerateResponse:
    quiz_id, generated_at, questions = generate_quiz(payload.subject, payload.topic, payload.num_questions)
    payload_questions = [q.model_dump() for q in questions]
    save_quiz(quiz_id, payload.subject, payload.topic, payload_questions)
    return QuizGenerateResponse(
        quiz_id=quiz_id,
        subject=payload.subject,
        topic=payload.topic,
        generated_at=generated_at,
        questions=questions,
    )


@app.post("/quiz/{quiz_id}/submit", response_model=QuizSubmitResponse)
def quiz_submit(quiz_id: str, payload: QuizSubmitRequest) -> QuizSubmitResponse:
    quiz = get_quiz(quiz_id)
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")

    score, max_score, percentage, feedback = evaluate_quiz(quiz["questions"], payload.answers)
    save_quiz_attempt(
        quiz_id=quiz_id,
        subject=quiz["subject"],
        topic=quiz["topic"],
        answers=payload.answers,
        score=score,
        max_score=max_score,
        percentage=percentage,
    )
    return QuizSubmitResponse(score=score, max_score=max_score, percentage=percentage, feedback=feedback)


@app.get("/quiz/history")
def get_quiz_history() -> list[dict[str, Any]]:
    return quiz_history(limit=100)


@app.get("/export/schedule.pdf")
def export_schedule_pdf() -> Response:
    tasks = list_tasks(start_date=date.today(), end_date=date.today() + timedelta(days=21))
    if not tasks:
        raise HTTPException(status_code=404, detail="No upcoming tasks available for export.")

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "AI Study Planner - Schedule Export", ln=True)
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 8, f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}", ln=True)
    pdf.ln(2)

    current_day = None
    for task in tasks:
        task_day = str(task["task_date"])
        if task_day != current_day:
            current_day = task_day
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 12)
            pdf.cell(0, 8, current_day, ln=True)
        pdf.set_font("Helvetica", "", 10)
        line = f"- {task['subject_name']}: {float(task['planned_hours']):.1f}h ({task['status']})"
        pdf.set_x(10)
        pdf.multi_cell(190, 6, line)

    raw_pdf = pdf.output(dest="S")
    pdf_bytes = raw_pdf.encode("latin-1") if isinstance(raw_pdf, str) else bytes(raw_pdf)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=study_schedule.pdf"},
    )
