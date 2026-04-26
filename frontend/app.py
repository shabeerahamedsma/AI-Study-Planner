from datetime import date, timedelta
from typing import Any

import pandas as pd
import plotly.express as px
import requests
import streamlit as st


st.set_page_config(page_title="AI Study Planner", page_icon="📚", layout="wide")


def apply_theme(dark_mode: bool) -> None:
    if dark_mode:
        css = """
        <style>
        .stApp { background: linear-gradient(135deg, #0f172a 0%, #111827 45%, #0b1220 100%); color: #e5e7eb; }
        .block-container { padding-top: 1.2rem; }
        div[data-testid="stMetricValue"] { color: #f8fafc; }
        div[data-testid="stDataFrame"] { border: 1px solid #1f2937; border-radius: 8px; }
        </style>
        """
    else:
        css = """
        <style>
        .stApp { background: linear-gradient(135deg, #f8fafc 0%, #eef2ff 45%, #f8fafc 100%); }
        .block-container { padding-top: 1.2rem; }
        div[data-testid="stDataFrame"] { border: 1px solid #e5e7eb; border-radius: 8px; }
        </style>
        """
    st.markdown(css, unsafe_allow_html=True)


def api_call(method: str, base_url: str, path: str, **kwargs):
    url = f"{base_url.rstrip('/')}{path}"
    try:
        response = requests.request(method, url, timeout=30, **kwargs)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "")
        if content_type.startswith("application/json"):
            return response.json(), None
        return response.content, None
    except requests.HTTPError:
        try:
            detail = response.json()
        except Exception:
            detail = response.text
        return None, str(detail)
    except requests.RequestException as exc:
        return None, str(exc)


def render_notifications(base_url: str) -> None:
    payload, err = api_call("GET", base_url, "/notifications")
    if err:
        st.warning("Notifications unavailable. Start backend API first.")
        return
    for item in payload:
        level = item["level"]
        msg = item["message"]
        if level == "error":
            st.error(msg)
        elif level == "warning":
            st.warning(msg)
        else:
            st.info(msg)


def planner_tab(base_url: str) -> None:
    st.subheader("Planner Input")
    st.caption("Define subjects, deadlines, difficulty, and available hours per day.")

    if "subjects_df" not in st.session_state:
        st.session_state["subjects_df"] = pd.DataFrame(
            [
                {
                    "name": "Mathematics",
                    "deadline": (date.today() + timedelta(days=14)).isoformat(),
                    "difficulty": 4,
                    "estimated_hours": 18,
                },
                {
                    "name": "Physics",
                    "deadline": (date.today() + timedelta(days=10)).isoformat(),
                    "difficulty": 3,
                    "estimated_hours": 14,
                },
            ]
        )

    available_hours = st.slider("Available study hours per day", 1.0, 12.0, 4.0, 0.5, key="planner_available_hours")
    edited_df = st.data_editor(
        st.session_state["subjects_df"],
        num_rows="dynamic",
        use_container_width=True,
        column_config={
            "name": st.column_config.TextColumn("Subject / Topic"),
            "deadline": st.column_config.TextColumn("Deadline (YYYY-MM-DD)"),
            "difficulty": st.column_config.NumberColumn("Difficulty (1-5)", min_value=1, max_value=5, step=1),
            "estimated_hours": st.column_config.NumberColumn("Estimated Hours", min_value=1.0, max_value=300.0, step=1.0),
        },
    )
    st.session_state["subjects_df"] = edited_df

    col1, col2, col3 = st.columns([1, 1, 1.2])
    if col1.button("Generate Smart Schedule", type="primary", use_container_width=True):
        records = edited_df.to_dict(orient="records")
        subjects = []
        for rec in records:
            name = str(rec.get("name", "")).strip()
            deadline = str(rec.get("deadline", "")).strip()
            if not name or not deadline:
                continue
            subjects.append(
                {
                    "name": name,
                    "deadline": deadline,
                    "difficulty": int(rec.get("difficulty", 3) or 3),
                    "estimated_hours": float(rec.get("estimated_hours", 0) or 0) or None,
                }
            )
        result, err = api_call(
            "POST",
            base_url,
            "/planner/configure",
            json={"available_hours_per_day": available_hours, "subjects": subjects},
        )
        if err:
            st.error(f"Failed to configure planner: {err}")
        else:
            st.success(f"Schedule generated. {result['tasks_generated']} tasks created.")

    if col2.button("Regenerate Schedule", use_container_width=True):
        result, err = api_call("POST", base_url, "/scheduler/regenerate")
        if err:
            st.error(f"Regeneration failed: {err}")
        else:
            st.success(f"Schedule regenerated. {result['tasks_generated']} tasks created.")

    if col3.button("Auto Adjust (Planner + Material)", use_container_width=True):
        result, err = api_call("POST", base_url, "/scheduler/auto-adjust")
        if err:
            st.error(f"Auto-adjust failed: {err}")
        else:
            st.success(
                "Adjusted planner and material tasks. "
                f"Planner missed: {result.get('tasks_marked_missed', 0)}, "
                f"Material adjusted: {result.get('material_tasks_marked_missed', 0)}."
            )


def _flatten_day_plan(plan: list[dict[str, Any]]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for day in plan:
        for item in day["items"]:
            rows.append(
                {
                    "date": day["date"],
                    "topic": item["title"],
                    "hours": item["hours"],
                    "status": item["status"],
                    "day_total_hours": day["total_hours"],
                }
            )
    return pd.DataFrame(rows)


def material_tab(base_url: str) -> None:
    st.subheader("Upload Study Material")
    st.caption("Paste text or upload PDF/notes. The system summarizes, splits topics, and schedules smartly.")

    with st.expander("New Material Analysis", expanded=True):
        col1, col2 = st.columns(2)
        material_name = col1.text_input("Material Name", value="Operating Systems Notes")
        deadline = col2.date_input("Material Deadline", value=date.today() + timedelta(days=7))
        available_hours = st.slider("Study hours/day for this material", 1.0, 12.0, 3.0, 0.5, key="material_hours")
        text_input = st.text_area(
            "Paste Study Text (optional if uploading file)",
            height=180,
            placeholder="Paste textbook section, lecture notes, or topic content...",
        )
        uploaded = st.file_uploader("Upload PDF or Notes File", type=["pdf", "txt", "md"], key="material_upload")

        if st.button("Analyze Material & Generate Topic Schedule", type="primary"):
            files = None
            if uploaded is not None:
                files = {
                    "file": (
                        uploaded.name,
                        uploaded.getvalue(),
                        uploaded.type or "application/octet-stream",
                    )
                }
            data = {
                "name": material_name,
                "deadline": deadline.isoformat(),
                "available_hours_per_day": str(available_hours),
                "text_input": text_input,
            }
            result, err = api_call("POST", base_url, "/materials/analyze", data=data, files=files)
            if err:
                st.error(f"Material analysis failed: {err}")
            else:
                st.session_state["material_result"] = result
                st.success("Material analyzed and scheduled.")

    materials, list_err = api_call("GET", base_url, "/materials")
    if not list_err and materials:
        labels = {f"#{m['id']} - {m['name']} (deadline {m['deadline']})": m["id"] for m in materials}
        selected = st.selectbox("Load Existing Material Session", list(labels.keys()))
        if st.button("Load Selected Session"):
            material_id = labels[selected]
            result, err = api_call("GET", base_url, f"/materials/{material_id}")
            if err:
                st.error(f"Failed to load session: {err}")
            else:
                st.session_state["material_result"] = result

    material_result = st.session_state.get("material_result")
    if not material_result:
        st.info("Analyze or load a material session to view summary, topics, and plan.")
        return

    st.markdown("### Summary")
    st.write(material_result["summary"])
    info_col1, info_col2 = st.columns(2)
    info_col1.metric("Estimated Reading Time", f"{material_result['estimated_reading_minutes']} mins")
    info_col2.metric("Total Estimated Study", f"{material_result['total_estimated_hours']} h")

    st.markdown("### Key Concepts")
    if material_result["key_concepts"]:
        st.write(", ".join(material_result["key_concepts"]))
    else:
        st.write("No key concepts detected.")

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("### Definitions")
        for item in material_result["definitions"][:8]:
            st.write(f"- {item}")
    with col_b:
        st.markdown("### Important Points")
        for item in material_result["important_points"][:10]:
            st.write(f"- {item}")

    st.markdown("### Topic Breakdown (Editable)")
    topics_df = pd.DataFrame(material_result["topics"])
    if not topics_df.empty:
        editable = st.data_editor(
            topics_df[["id", "title", "short_summary", "estimated_hours", "complexity", "word_count"]],
            num_rows="dynamic",
            use_container_width=True,
            column_config={
                "title": st.column_config.TextColumn("Topic Title"),
                "short_summary": st.column_config.TextColumn("Short Summary"),
                "estimated_hours": st.column_config.NumberColumn("Estimated Hours", min_value=0.5, max_value=40.0, step=0.5),
                "complexity": st.column_config.NumberColumn("Complexity (1-5)", min_value=1.0, max_value=5.0, step=0.1),
                "word_count": st.column_config.NumberColumn("Word Count", min_value=10, max_value=10000, step=10),
            },
            key="material_topics_editor",
        )
        col_r1, col_r2 = st.columns(2)
        new_deadline = col_r1.date_input(
            "Reschedule Deadline",
            value=date.fromisoformat(material_result["day_wise_plan"][-1]["date"]) if material_result["day_wise_plan"] else date.today(),
            key="material_reschedule_deadline",
        )
        new_hours = col_r2.slider("Reschedule Hours/Day", 1.0, 12.0, 3.0, 0.5, key="material_reschedule_hours")

        if st.button("Regenerate Topic Schedule from Edited Topics"):
            topics_payload = []
            for rec in editable.to_dict(orient="records"):
                title = str(rec.get("title", "")).strip()
                summary = str(rec.get("short_summary", "")).strip()
                if not title or not summary:
                    continue
                topics_payload.append(
                    {
                        "title": title,
                        "short_summary": summary,
                        "estimated_hours": float(rec.get("estimated_hours", 1.0) or 1.0),
                        "complexity": float(rec.get("complexity", 3.0) or 3.0),
                        "word_count": int(rec.get("word_count", 100) or 100),
                    }
                )
            payload = {
                "deadline": new_deadline.isoformat(),
                "available_hours_per_day": new_hours,
                "topics": topics_payload,
            }
            material_id = material_result["material_id"]
            updated, err = api_call("PUT", base_url, f"/materials/{material_id}/reschedule", json=payload)
            if err:
                st.error(f"Regeneration failed: {err}")
            else:
                st.session_state["material_result"] = updated
                st.success("Topic schedule regenerated.")

    st.markdown("### Day-Wise Study Plan")
    day_df = _flatten_day_plan(material_result["day_wise_plan"])
    if day_df.empty:
        st.info("No day-wise plan generated yet.")
        return
    st.dataframe(day_df, use_container_width=True, hide_index=True)
    daily = day_df.groupby("date", as_index=False)["hours"].sum()
    fig = px.bar(daily, x="date", y="hours", title="Material Study Hours by Day")
    st.plotly_chart(fig, use_container_width=True)


def timetable_tab(base_url: str) -> None:
    st.subheader("Generated Timetable (Combined)")
    start = date.today()
    end = start + timedelta(days=14)
    tasks, err = api_call("GET", base_url, f"/timetable/combined?start_date={start.isoformat()}&end_date={end.isoformat()}")
    if err:
        st.error(f"Unable to load timetable: {err}")
        return
    if not tasks:
        st.info("No tasks found. Configure planner or analyze study material first.")
        return

    task_df = pd.DataFrame(tasks)
    st.dataframe(
        task_df[["source", "task_id", "task_date", "item_name", "title", "planned_hours", "status"]],
        use_container_width=True,
        hide_index=True,
    )

    daily = task_df.groupby("task_date", as_index=False)["planned_hours"].sum()
    fig = px.bar(daily, x="task_date", y="planned_hours", color_discrete_sequence=["#0ea5e9"], title="Daily Planned Hours")
    st.plotly_chart(fig, use_container_width=True)

    pending = task_df[task_df["status"] == "pending"].copy()
    if not pending.empty:
        st.markdown("#### Update Task Status")
        pending["label"] = pending.apply(
            lambda r: f"{r['source'].upper()} | #{r['task_id']} | {r['task_date']} | {r['item_name']} - {r['title']}",
            axis=1,
        )
        label = st.selectbox("Pending Task", pending["label"].tolist())
        selected = pending[pending["label"] == label].iloc[0]
        new_status = st.radio("Set status", ["completed", "missed"], horizontal=True, key="combined_status_radio")
        if st.button("Apply Status Update", key="combined_status_btn"):
            source = selected["source"]
            task_id = int(selected["task_id"])
            if source == "planner":
                _, patch_err = api_call("PATCH", base_url, f"/tasks/{task_id}/status", json={"status": new_status})
            else:
                _, patch_err = api_call("PATCH", base_url, f"/materials/tasks/{task_id}/status", json={"status": new_status})
            if patch_err:
                st.error(f"Status update failed: {patch_err}")
            else:
                st.success(f"{source.title()} task #{task_id} marked as {new_status}.")

    st.markdown("#### Export Schedule")
    pdf_data, pdf_err = api_call("GET", base_url, "/export/schedule.pdf")
    if pdf_err:
        st.info("PDF export available once schedule has upcoming tasks.")
    else:
        st.download_button("Download Combined Schedule PDF", data=pdf_data, file_name="study_schedule.pdf", mime="application/pdf")


def progress_tab(base_url: str) -> None:
    st.subheader("Progress Tracker")
    planner_progress, planner_err = api_call("GET", base_url, "/progress")
    material_progress, material_err = api_call("GET", base_url, "/materials/progress")
    if planner_err and material_err:
        st.error(f"Unable to load progress: {planner_err}")
        return

    planner_pct = planner_progress["overall_completion_pct"] if planner_progress else 0.0
    material_pct = material_progress["overall_completion_pct"] if material_progress else 0.0
    streak = planner_progress["streak_days"] if planner_progress else 0
    combined_pct = round((planner_pct + material_pct) / (2 if material_progress else 1), 2)

    col1, col2, col3 = st.columns(3)
    col1.metric("Planner Completion", f"{planner_pct}%")
    col2.metric("Material Completion", f"{material_pct}%")
    col3.metric("Study Streak", f"{streak} day(s)")
    st.progress(min(100.0, max(0.0, combined_pct)) / 100)
    st.caption(f"Combined completion signal: {combined_pct}%")

    if planner_progress and planner_progress.get("subjects"):
        st.markdown("### Subject Progress")
        for subj in planner_progress["subjects"]:
            st.write(
                f"**{subj['subject_name']}** - {subj['completion_pct']}% "
                f"({subj['completed_hours']}h / {subj['total_hours']}h)"
            )
            st.progress(min(100, max(0, subj["completion_pct"])) / 100)
        df = pd.DataFrame(planner_progress["subjects"])
        fig = px.bar(df, x="subject_name", y="completion_pct", color="completion_pct", title="Completion % by Subject", range_y=[0, 100])
        st.plotly_chart(fig, use_container_width=True)

    if material_progress and material_progress.get("items"):
        st.markdown("### Material Progress")
        dfm = pd.DataFrame(material_progress["items"])
        st.dataframe(dfm, use_container_width=True, hide_index=True)
        fig_m = px.bar(dfm, x="material_name", y="completion_pct", color="completion_pct", title="Completion % by Material", range_y=[0, 100])
        st.plotly_chart(fig_m, use_container_width=True)


def quiz_tab(base_url: str) -> None:
    st.subheader("Quiz Generator")
    col1, col2, col3 = st.columns([1, 1, 0.7])
    subject = col1.text_input("Subject", value="Mathematics")
    topic = col2.text_input("Topic", value="Calculus Basics")
    count = col3.number_input("Questions", min_value=3, max_value=15, value=5, step=1)

    if st.button("Generate Quiz", type="primary", key="quiz_generate_btn"):
        result, err = api_call(
            "POST",
            base_url,
            "/quiz/generate",
            json={"subject": subject, "topic": topic, "num_questions": int(count)},
        )
        if err:
            st.error(f"Quiz generation failed: {err}")
        else:
            st.session_state["current_quiz"] = result
            st.success("Quiz generated.")

    current_quiz = st.session_state.get("current_quiz")
    if current_quiz:
        st.markdown(f"**Quiz ID:** `{current_quiz['quiz_id']}`")
        answers: list[str] = []
        for q in current_quiz["questions"]:
            st.write(f"**Q{q['id']}. {q['question']}**")
            if q["qtype"] == "mcq":
                ans = st.radio(
                    f"Select answer for Q{q['id']}",
                    q["options"],
                    key=f"quiz_{current_quiz['quiz_id']}_{q['id']}",
                )
            else:
                ans = st.text_area(
                    f"Your answer for Q{q['id']}",
                    key=f"quiz_short_{current_quiz['quiz_id']}_{q['id']}",
                    height=80,
                )
            answers.append(ans)
        if st.button("Submit Quiz", key="quiz_submit_btn"):
            result, err = api_call(
                "POST",
                base_url,
                f"/quiz/{current_quiz['quiz_id']}/submit",
                json={"answers": answers},
            )
            if err:
                st.error(f"Quiz submit failed: {err}")
            else:
                st.success(f"Score: {result['score']} / {result['max_score']} ({result['percentage']}%)")
                for line in result["feedback"]:
                    st.write(f"- {line}")

    st.markdown("#### Quiz History")
    history, err = api_call("GET", base_url, "/quiz/history")
    if err:
        st.info("Quiz history unavailable.")
    elif not history:
        st.info("No quiz attempts yet.")
    else:
        st.dataframe(pd.DataFrame(history), use_container_width=True, hide_index=True)


def main() -> None:
    st.title("AI Study Planner (Smart Scheduler)")
    st.caption("Smart scheduling, material analysis, dynamic adjustments, progress tracking, and AI quizzes.")

    with st.sidebar:
        st.header("Settings")
        base_url = st.text_input("Backend API URL", "http://localhost:8000")
        dark_mode = st.toggle("Dark Mode", value=True)
        if st.button("Refresh Notifications"):
            st.rerun()
        st.markdown("Use `uvicorn backend.main:app --reload` to run API.")

    apply_theme(dark_mode)
    render_notifications(base_url)

    tab1, tab2, tab3, tab4, tab5 = st.tabs(
        ["Input Form", "Upload Study Material", "Generated Timetable", "Progress Tracker", "Quiz Section"]
    )
    with tab1:
        planner_tab(base_url)
    with tab2:
        material_tab(base_url)
    with tab3:
        timetable_tab(base_url)
    with tab4:
        progress_tab(base_url)
    with tab5:
        quiz_tab(base_url)


if __name__ == "__main__":
    main()
