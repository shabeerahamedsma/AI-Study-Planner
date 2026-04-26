from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable


@dataclass
class SubjectState:
    subject_id: int
    name: str
    deadline: date
    difficulty: int
    total_hours: float
    remaining_hours: float


def estimate_total_hours(difficulty: int, days_until_deadline: int) -> float:
    baseline = 6 + (difficulty * 3.5)
    urgency_buffer = max(0, min(days_until_deadline, 30)) * 0.25
    return round(max(6.0, baseline + urgency_buffer), 1)


def _burnout_factor(study_day: date) -> float:
    if study_day.weekday() == 6:
        return 0.7
    if study_day.weekday() == 5:
        return 0.9
    return 1.0


def _priority(subject: SubjectState, on_day: date) -> float:
    days_left = max(1, (subject.deadline - on_day).days + 1)
    urgency = 1 / days_left
    difficulty_boost = 1 + (subject.difficulty * 0.22)
    completion_pressure = 1 + (subject.remaining_hours / max(subject.total_hours, 1))
    return urgency * difficulty_boost * completion_pressure


def build_subject_states(
    subjects: Iterable[dict],
    completed_hours_map: dict[int, float],
) -> list[SubjectState]:
    states: list[SubjectState] = []
    for raw in subjects:
        subject_id = int(raw["id"])
        completed = completed_hours_map.get(subject_id, 0.0)
        total_hours = float(raw["total_hours"])
        remaining = max(0.0, round(total_hours - completed, 2))
        states.append(
            SubjectState(
                subject_id=subject_id,
                name=raw["name"],
                deadline=date.fromisoformat(str(raw["deadline"])),
                difficulty=int(raw["difficulty"]),
                total_hours=total_hours,
                remaining_hours=remaining,
            )
        )
    return states


def generate_schedule(
    subjects: Iterable[dict],
    available_hours_per_day: float,
    start_date: date,
    completed_hours_map: dict[int, float] | None = None,
) -> list[dict]:
    completed_hours_map = completed_hours_map or {}
    states = build_subject_states(subjects, completed_hours_map)
    if not states:
        return []

    max_deadline = max(s.deadline for s in states)
    assignments: dict[tuple[date, int], dict] = defaultdict(lambda: {"planned_hours": 0.0, "priority": 0.0})

    study_day = start_date
    while study_day <= max_deadline:
        active_subjects = [s for s in states if s.remaining_hours > 0.0 and s.deadline >= study_day]
        if not active_subjects:
            study_day += timedelta(days=1)
            continue

        day_capacity = round(available_hours_per_day * _burnout_factor(study_day), 2)
        daily_subject_cap = max(1.0, day_capacity * 0.55)
        subject_daily_hours: dict[int, float] = defaultdict(float)

        while day_capacity >= 0.5:
            candidates = [s for s in active_subjects if s.remaining_hours > 0.0]
            if not candidates:
                break

            candidates.sort(key=lambda s: _priority(s, study_day), reverse=True)
            selected = None
            for c in candidates:
                if subject_daily_hours[c.subject_id] < daily_subject_cap:
                    selected = c
                    break
            if not selected:
                break

            step = min(
                1.0,
                day_capacity,
                selected.remaining_hours,
                daily_subject_cap - subject_daily_hours[selected.subject_id],
            )
            if step < 0.5:
                break

            key = (study_day, selected.subject_id)
            assignments[key]["planned_hours"] += round(step, 2)
            assignments[key]["priority"] = max(assignments[key]["priority"], _priority(selected, study_day))

            selected.remaining_hours = round(selected.remaining_hours - step, 2)
            subject_daily_hours[selected.subject_id] += round(step, 2)
            day_capacity = round(day_capacity - step, 2)

        study_day += timedelta(days=1)

    tasks: list[dict] = []
    for (task_day, subject_id), data in sorted(assignments.items(), key=lambda x: (x[0][0], -x[1]["priority"])):
        subject = next(s for s in states if s.subject_id == subject_id)
        tasks.append(
            {
                "subject_id": subject_id,
                "task_date": task_day.isoformat(),
                "planned_hours": round(data["planned_hours"], 2),
                "status": "pending",
                "title": f"{subject.name} Focus Session",
                "priority": round(data["priority"], 5),
            }
        )
    return tasks
