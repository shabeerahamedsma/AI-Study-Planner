from datetime import date, timedelta
from typing import Any


def _day_capacity(study_day: date, available_hours_per_day: float) -> float:
    if study_day.weekday() == 6:
        return round(available_hours_per_day * 0.75, 2)
    if study_day.weekday() == 5:
        return round(available_hours_per_day * 0.9, 2)
    return round(available_hours_per_day, 2)


def schedule_topics(
    topics: list[dict[str, Any]],
    start_date: date,
    deadline: date,
    available_hours_per_day: float,
) -> list[dict[str, Any]]:
    if deadline < start_date:
        raise ValueError("Deadline must be today or in the future.")

    days = []
    cursor = start_date
    while cursor <= deadline:
        days.append({"date": cursor, "capacity": _day_capacity(cursor, available_hours_per_day), "load": 0.0})
        cursor += timedelta(days=1)

    ranked_topics = sorted(
        topics,
        key=lambda t: (float(t.get("complexity", 1.0)), float(t.get("estimated_hours", 1.0))),
        reverse=True,
    )

    assignments: list[dict[str, Any]] = []
    for topic in ranked_topics:
        topic_id = int(topic["id"])
        remaining = float(topic.get("remaining_hours", topic.get("estimated_hours", 0)))
        if remaining <= 0:
            continue
        priority = round(float(topic.get("complexity", 1.0)) * 0.6 + float(topic.get("estimated_hours", 0.5)) * 0.4, 4)

        while remaining > 0.01:
            candidate_idx = None
            candidate_score = None
            for idx, day in enumerate(days):
                available = day["capacity"] - day["load"]
                if available < 0.5:
                    continue
                balance_score = day["load"]
                early_penalty = idx * 0.12
                score = balance_score + early_penalty
                if candidate_score is None or score < candidate_score:
                    candidate_score = score
                    candidate_idx = idx

            if candidate_idx is None:
                candidate_idx = min(range(len(days)), key=lambda i: days[i]["load"])

            chosen = days[candidate_idx]
            available = max(0.5, chosen["capacity"] - chosen["load"])
            block = min(remaining, available)
            block = round(block, 2)
            if block < 0.5 and remaining >= 0.5:
                block = 0.5

            assignments.append(
                {
                    "topic_id": topic_id,
                    "task_date": chosen["date"].isoformat(),
                    "planned_hours": block,
                    "status": "pending",
                    "priority": priority,
                }
            )
            chosen["load"] = round(chosen["load"] + block, 2)
            remaining = round(remaining - block, 2)

    assignments.sort(key=lambda a: (a["task_date"], -a["priority"], a["topic_id"]))
    return assignments
