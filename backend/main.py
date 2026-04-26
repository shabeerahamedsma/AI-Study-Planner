from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fpdf import FPDF

from .material_analyzer import (
    analyze_material_text,
    compute_reading_time_minutes,
    estimate_total_hours_from_topics,
    extract_text_from_material,
    format_daywise_plan,
)
from .quiz_engine import evaluate_quiz, generate_quiz
from .scheduler import estimate_total_hours, generate_schedule
from .schemas import (
    DayPlanItemOut,
    DayPlanOut,
    MaterialAnalyzeResponse,
    MaterialProgressItemOut,
    MaterialProgressOut,
    MaterialRescheduleRequest,
    MaterialSummaryOut,
    MaterialTaskOut,
    MaterialTopicOut,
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
    TimetableItemOut,
)
from .storage import (
    auto_mark_missed,
    auto_mark_missed_material_tasks,
    completed_hours_by_subject,
    completed_study_dates,
    create_material_session,
    delete_all_material_tasks,
    delete_pending_material_tasks_on_or_after,
    delete_pending_tasks_on_or_after,
    get_material_session,
    get_material_task,
    get_quiz,
    get_settings,
    get_task,
    init_db,
    insert_material_schedule_tasks,
    insert_tasks,
    list_material_sessions,
    list_material_tasks,
    list_material_topics,
    list_subjects,
    list_tasks,
    mark_missed_material_tasks_for_material,
    material_progress_items,
    quiz_history,
    replace_material_topics,
    replace_subjects,
    save_quiz,
    save_quiz_attempt,
    set_material_task_status,
    set_settings,
    set_task_status,
    topic_completed_hours,
    update_material_session_settings,
)
from .topic_scheduler import schedule_topics


ROOT_DIR = Path(__file__).resolve().parents[1]
EXPORT_DIR = ROOT_DIR / "data" / "exports"

app = FastAPI(title="AI Study Planner API", version="2.0.0")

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
    return [
        SubjectOut(
            id=int(row["id"]),
            name=row["name"],
            deadline=date.fromisoformat(str(row["deadline"])),
            difficulty=int(row["difficulty"]),
            total_hours=float(row["total_hours"]),
        )
        for row in rows
    ]


def _coerce_tasks(rows: list[dict[str, Any]]) -> list[TaskOut]:
    return [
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
        for row in rows
    ]


def _coerce_material_topics(rows: list[dict[str, Any]]) -> list[MaterialTopicOut]:
    return [
        MaterialTopicOut(
            id=int(row["id"]),
            material_id=int(row["material_id"]),
            topic_order=int(row["topic_order"]),
            title=row["title"],
            short_summary=row["short_summary"],
            estimated_hours=float(row["estimated_hours"]),
            complexity=float(row["complexity"]),
            word_count=int(row["word_count"]),
        )
        for row in rows
    ]


def _coerce_material_tasks(rows: list[dict[str, Any]]) -> list[MaterialTaskOut]:
    return [
        MaterialTaskOut(
            id=int(row["id"]),
            material_id=int(row["material_id"]),
            topic_id=int(row["topic_id"]),
            task_date=date.fromisoformat(str(row["task_date"])),
            planned_hours=float(row["planned_hours"]),
            status=row["status"],
            priority=float(row["priority"]),
            topic_title=row["topic_title"],
            material_name=row["material_name"],
        )
        for row in rows
    ]


def _to_day_plan(rows: list[dict[str, Any]]) -> list[DayPlanOut]:
    payload = format_daywise_plan(rows)
    out: list[DayPlanOut] = []
    for day in payload:
        out.append(
            DayPlanOut(
                date=date.fromisoformat(day["date"]),
                total_hours=float(day["total_hours"]),
                items=[
                    DayPlanItemOut(
                        topic_id=int(item["topic_id"]),
                        title=item["title"],
                        hours=float(item["hours"]),
                        status=item["status"],
                    )
                    for item in day["items"]
                ],
            )
        )
    return out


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


def _material_topics_with_remaining(material_id: int) -> list[dict[str, Any]]:
    topics = list_material_topics(material_id)
    completed_map = topic_completed_hours(material_id)
    payload: list[dict[str, Any]] = []
    for topic in topics:
        estimated = float(topic["estimated_hours"])
        completed = completed_map.get(int(topic["id"]), 0.0)
        remaining = max(0.0, round(estimated - completed, 2))
        if remaining <= 0:
            continue
        payload.append(
            {
                "id": int(topic["id"]),
                "title": topic["title"],
                "estimated_hours": estimated,
                "remaining_hours": remaining,
                "complexity": float(topic["complexity"]),
            }
        )
    return payload


def _regenerate_material_schedule(material_id: int, from_day: date, reset_all: bool = False) -> int:
    material = get_material_session(material_id)
    if not material:
        raise HTTPException(status_code=404, detail="Material session not found.")
    deadline = date.fromisoformat(str(material["deadline"]))
    if deadline < from_day:
        return 0
    if reset_all:
        delete_all_material_tasks(material_id)
    else:
        delete_pending_material_tasks_on_or_after(material_id, from_day)
    topics_remaining = _material_topics_with_remaining(material_id)
    if not topics_remaining:
        return 0
    assignments = schedule_topics(
        topics=topics_remaining,
        start_date=from_day,
        deadline=deadline,
        available_hours_per_day=float(material["available_hours_per_day"]),
    )
    insert_material_schedule_tasks(material_id, assignments)
    return len(assignments)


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
def get_tasks(start_date: date | None = Query(default=None), end_date: date | None = Query(default=None)) -> list[TaskOut]:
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
    today = date.today()
    marked = auto_mark_missed(today)
    regenerated = _regenerate_schedule(today) if marked > 0 else 0
    material_ids = auto_mark_missed_material_tasks(today)
    material_regenerated = 0
    for material_id in material_ids:
        material_regenerated += _regenerate_material_schedule(material_id, today)
    return {
        "message": "Auto-adjust complete.",
        "tasks_marked_missed": marked,
        "tasks_regenerated": regenerated,
        "material_tasks_marked_missed": len(material_ids),
        "material_tasks_regenerated": material_regenerated,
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


@app.get("/materials/progress", response_model=MaterialProgressOut)
def material_progress() -> MaterialProgressOut:
    items_raw = material_progress_items()
    items = [
        MaterialProgressItemOut(
            material_id=int(item["material_id"]),
            material_name=item["material_name"],
            completed_hours=float(item["completed_hours"]),
            pending_hours=float(item["pending_hours"]),
            completion_pct=float(item["completion_pct"]),
            deadline=date.fromisoformat(str(item["deadline"])),
        )
        for item in items_raw
    ]
    total_completed = sum(item.completed_hours for item in items)
    total_hours = sum(item.completed_hours + item.pending_hours for item in items)
    pct = round((total_completed / total_hours) * 100, 2) if total_hours else 0.0
    return MaterialProgressOut(overall_completion_pct=pct, items=items)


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
                message=f"{marked} planner task(s) were auto-rescheduled. {regenerated} new planner tasks generated.",
            )
        )

    material_marked_ids = auto_mark_missed_material_tasks(today)
    if material_marked_ids:
        count = 0
        for material_id in material_marked_ids:
            count += _regenerate_material_schedule(material_id, today)
        messages.append(
            NotificationOut(
                level="warning",
                message=f"{len(material_marked_ids)} material plan(s) were auto-adjusted. {count} topic task(s) regenerated.",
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
                    message=f"Deadline approaching for {subject['name']} in {days_left} day(s). Remaining: {remaining:.1f}h.",
                )
            )

    material_items = material_progress_items()
    for item in material_items:
        days_left = (date.fromisoformat(str(item["deadline"])) - today).days
        if 0 <= days_left <= 3 and float(item["pending_hours"]) > 0:
            messages.append(
                NotificationOut(
                    level="warning",
                    message=f"Material '{item['material_name']}' deadline in {days_left} day(s). Pending: {float(item['pending_hours']):.1f}h.",
                )
            )

    planner_today = [t for t in list_tasks(start_date=today, end_date=today) if t["status"] == "pending"]
    material_today = [t for t in list_material_tasks(start_date=today, end_date=today) if t["status"] == "pending"]
    total_today = len(planner_today) + len(material_today)
    if total_today > 0:
        total_hours = sum(float(t["planned_hours"]) for t in planner_today + material_today)
        messages.append(
            NotificationOut(
                level="info",
                message=f"Daily reminder: {total_today} pending task(s) today, total {total_hours:.1f}h.",
            )
        )
    else:
        messages.append(NotificationOut(level="info", message="Daily reminder: no pending tasks for today."))

    return messages


@app.post("/materials/analyze", response_model=MaterialAnalyzeResponse)
async def analyze_material(
    name: str = Form(...),
    deadline: date = Form(...),
    available_hours_per_day: float = Form(..., ge=1, le=16),
    text_input: str = Form(default=""),
    file: UploadFile | None = File(default=None),
) -> MaterialAnalyzeResponse:
    if deadline < date.today():
        raise HTTPException(status_code=400, detail="Deadline must be today or in the future.")
    file_bytes = await file.read() if file else None
    raw_text, source_type = extract_text_from_material(text_input, file.filename if file else None, file_bytes)
    if not raw_text.strip():
        raise HTTPException(status_code=400, detail="No study material text found. Paste text or upload a file.")

    analysis = analyze_material_text(raw_text)
    topics = analysis["topics"]
    material_id = create_material_session(
        {
            "name": name.strip(),
            "source_type": source_type,
            "source_filename": file.filename if file else None,
            "raw_text": raw_text,
            "cleaned_text": analysis["cleaned_text"],
            "summary": analysis["summary"],
            "key_concepts": analysis["key_concepts"],
            "definitions": analysis["definitions"],
            "important_points": analysis["important_points"],
            "estimated_reading_minutes": compute_reading_time_minutes(analysis["cleaned_text"]),
            "deadline": deadline,
            "available_hours_per_day": available_hours_per_day,
        }
    )

    topic_rows = replace_material_topics(material_id, topics, clear_tasks=True)
    schedule_input = [
        {
            "id": int(topic["id"]),
            "title": topic["title"],
            "estimated_hours": float(topic["estimated_hours"]),
            "remaining_hours": float(topic["estimated_hours"]),
            "complexity": float(topic["complexity"]),
        }
        for topic in topic_rows
    ]
    assignments = schedule_topics(
        topics=schedule_input,
        start_date=date.today(),
        deadline=deadline,
        available_hours_per_day=available_hours_per_day,
    )
    insert_material_schedule_tasks(material_id, assignments)
    task_rows = list_material_tasks(material_id=material_id)

    return MaterialAnalyzeResponse(
        material_id=material_id,
        material_name=name.strip(),
        summary=analysis["summary"],
        key_concepts=analysis["key_concepts"],
        definitions=analysis["definitions"],
        important_points=analysis["important_points"],
        estimated_reading_minutes=compute_reading_time_minutes(analysis["cleaned_text"]),
        total_estimated_hours=estimate_total_hours_from_topics(topic_rows),
        topics=_coerce_material_topics(topic_rows),
        day_wise_plan=_to_day_plan(task_rows),
    )


@app.get("/materials", response_model=list[MaterialSummaryOut])
def materials_list() -> list[MaterialSummaryOut]:
    rows = list_material_sessions()
    return [
        MaterialSummaryOut(
            id=int(row["id"]),
            name=row["name"],
            source_type=row["source_type"],
            deadline=date.fromisoformat(str(row["deadline"])),
            available_hours_per_day=float(row["available_hours_per_day"]),
            total_estimated_hours=float(row["total_estimated_hours"]),
            created_at=datetime.fromisoformat(str(row["created_at"])),
        )
        for row in rows
    ]


@app.get("/materials/{material_id}", response_model=MaterialAnalyzeResponse)
def material_detail(material_id: int) -> MaterialAnalyzeResponse:
    material = get_material_session(material_id)
    if not material:
        raise HTTPException(status_code=404, detail="Material session not found.")
    topics = list_material_topics(material_id)
    tasks = list_material_tasks(material_id=material_id)
    return MaterialAnalyzeResponse(
        material_id=material_id,
        material_name=material["name"],
        summary=material["summary"],
        key_concepts=material["key_concepts"],
        definitions=material["definitions"],
        important_points=material["important_points"],
        estimated_reading_minutes=int(material["estimated_reading_minutes"]),
        total_estimated_hours=estimate_total_hours_from_topics(topics),
        topics=_coerce_material_topics(topics),
        day_wise_plan=_to_day_plan(tasks),
    )


@app.put("/materials/{material_id}/reschedule", response_model=MaterialAnalyzeResponse)
def material_reschedule(material_id: int, payload: MaterialRescheduleRequest) -> MaterialAnalyzeResponse:
    material = get_material_session(material_id)
    if not material:
        raise HTTPException(status_code=404, detail="Material session not found.")
    deadline = payload.deadline or date.fromisoformat(str(material["deadline"]))
    available = payload.available_hours_per_day if payload.available_hours_per_day is not None else float(
        material["available_hours_per_day"]
    )
    if deadline < date.today():
        raise HTTPException(status_code=400, detail="Deadline must be today or in the future.")

    update_material_session_settings(material_id, deadline=deadline, available_hours_per_day=available)
    if payload.topics is not None:
        topic_payload = [
            {
                "title": t.title.strip(),
                "short_summary": t.short_summary.strip(),
                "estimated_hours": float(t.estimated_hours),
                "complexity": float(t.complexity),
                "word_count": int(t.word_count),
            }
            for t in payload.topics
            if t.title.strip()
        ]
        if not topic_payload:
            raise HTTPException(status_code=400, detail="At least one topic is required for rescheduling.")
        replace_material_topics(material_id, topic_payload, clear_tasks=True)
        _regenerate_material_schedule(material_id, date.today(), reset_all=True)
    else:
        mark_missed_material_tasks_for_material(material_id, date.today())
        _regenerate_material_schedule(material_id, date.today(), reset_all=False)

    refreshed = get_material_session(material_id)
    topics = list_material_topics(material_id)
    tasks = list_material_tasks(material_id=material_id)
    return MaterialAnalyzeResponse(
        material_id=material_id,
        material_name=refreshed["name"],
        summary=refreshed["summary"],
        key_concepts=refreshed["key_concepts"],
        definitions=refreshed["definitions"],
        important_points=refreshed["important_points"],
        estimated_reading_minutes=int(refreshed["estimated_reading_minutes"]),
        total_estimated_hours=estimate_total_hours_from_topics(topics),
        topics=_coerce_material_topics(topics),
        day_wise_plan=_to_day_plan(tasks),
    )


@app.get("/materials/{material_id}/tasks", response_model=list[MaterialTaskOut])
def material_tasks(material_id: int) -> list[MaterialTaskOut]:
    if not get_material_session(material_id):
        raise HTTPException(status_code=404, detail="Material session not found.")
    return _coerce_material_tasks(list_material_tasks(material_id=material_id))


@app.patch("/materials/tasks/{task_id}/status")
def update_material_task_status(task_id: int, payload: TaskStatusUpdateRequest) -> dict[str, Any]:
    task = get_material_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Material task not found.")
    set_material_task_status(task_id, payload.status)
    regenerated = 0
    if payload.status == "missed":
        regenerated = _regenerate_material_schedule(int(task["material_id"]), date.today())
    return {
        "message": "Material task updated.",
        "task_id": task_id,
        "status": payload.status,
        "tasks_regenerated": regenerated,
    }


@app.post("/materials/auto-adjust")
def auto_adjust_material_tasks() -> dict[str, Any]:
    today = date.today()
    material_ids = auto_mark_missed_material_tasks(today)
    regenerated = 0
    for material_id in material_ids:
        regenerated += _regenerate_material_schedule(material_id, today)
    return {
        "message": "Material auto-adjust complete.",
        "materials_adjusted": len(material_ids),
        "tasks_regenerated": regenerated,
    }


@app.get("/timetable/combined", response_model=list[TimetableItemOut])
def timetable_combined(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
) -> list[TimetableItemOut]:
    planner_rows = list_tasks(start_date=start_date, end_date=end_date)
    material_rows = list_material_tasks(start_date=start_date, end_date=end_date)
    combined: list[TimetableItemOut] = []
    for row in planner_rows:
        combined.append(
            TimetableItemOut(
                source="planner",
                task_id=int(row["id"]),
                task_date=date.fromisoformat(str(row["task_date"])),
                item_name=row["subject_name"],
                title=row["title"],
                planned_hours=float(row["planned_hours"]),
                status=row["status"],
                priority=float(row["priority"]),
            )
        )
    for row in material_rows:
        combined.append(
            TimetableItemOut(
                source="material",
                task_id=int(row["id"]),
                task_date=date.fromisoformat(str(row["task_date"])),
                item_name=row["material_name"],
                title=row["topic_title"],
                planned_hours=float(row["planned_hours"]),
                status=row["status"],
                priority=float(row["priority"]),
            )
        )
    combined.sort(key=lambda x: (x.task_date, -x.priority, x.task_id))
    return combined


@app.post("/quiz/generate", response_model=QuizGenerateResponse)
def quiz_generate(payload: QuizGenerateRequest) -> QuizGenerateResponse:
    quiz_id, generated_at, questions = generate_quiz(payload.subject, payload.topic, payload.num_questions)
    save_quiz(quiz_id, payload.subject, payload.topic, [q.model_dump() for q in questions])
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
    start = date.today()
    end = date.today() + timedelta(days=21)
    planner = list_tasks(start_date=start, end_date=end)
    material = list_material_tasks(start_date=start, end_date=end)
    combined = []
    for row in planner:
        combined.append(
            {
                "date": str(row["task_date"]),
                "line": f"[Planner] {row['subject_name']}: {float(row['planned_hours']):.1f}h ({row['status']})",
                "priority": float(row["priority"]),
            }
        )
    for row in material:
        combined.append(
            {
                "date": str(row["task_date"]),
                "line": f"[Material] {row['material_name']} - {row['topic_title']}: {float(row['planned_hours']):.1f}h ({row['status']})",
                "priority": float(row["priority"]),
            }
        )
    if not combined:
        raise HTTPException(status_code=404, detail="No upcoming tasks available for export.")

    combined.sort(key=lambda x: (x["date"], -x["priority"]))
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "AI Study Planner - Combined Schedule Export", ln=True)
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 8, f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}", ln=True)
    pdf.ln(2)

    current_day = None
    for item in combined:
        if item["date"] != current_day:
            current_day = item["date"]
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 12)
            pdf.cell(0, 8, current_day, ln=True)
        pdf.set_font("Helvetica", "", 10)
        pdf.set_x(10)
        pdf.multi_cell(190, 6, f"- {item['line']}")

    raw_pdf = pdf.output(dest="S")
    pdf_bytes = raw_pdf.encode("latin-1") if isinstance(raw_pdf, str) else bytes(raw_pdf)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=study_schedule.pdf"},
    )
