from datetime import date, timedelta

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
        response = requests.request(method, url, timeout=20, **kwargs)
        response.raise_for_status()
        if response.headers.get("content-type", "").startswith("application/json"):
            return response.json(), None
        return response.content, None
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

    available_hours = st.slider("Available study hours per day", 1.0, 12.0, 4.0, 0.5)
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

        payload = {
            "available_hours_per_day": available_hours,
            "subjects": subjects,
        }
        result, err = api_call("POST", base_url, "/planner/configure", json=payload)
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

    if col3.button("Auto Adjust (Missed Tasks)", use_container_width=True):
        result, err = api_call("POST", base_url, "/scheduler/auto-adjust")
        if err:
            st.error(f"Auto-adjust failed: {err}")
        else:
            st.success(
                f"Adjusted. Missed: {result['tasks_marked_missed']}, Regenerated: {result['tasks_regenerated']}."
            )


def timetable_tab(base_url: str) -> None:
    st.subheader("Generated Timetable")

    start = date.today()
    end = start + timedelta(days=14)
    tasks, err = api_call(
        "GET",
        base_url,
        f"/tasks?start_date={start.isoformat()}&end_date={end.isoformat()}",
    )
    if err:
        st.error(f"Unable to load tasks: {err}")
        return
    if not tasks:
        st.info("No tasks found. Configure planner first.")
        return

    task_df = pd.DataFrame(tasks)
    st.dataframe(
        task_df[["id", "task_date", "subject_name", "planned_hours", "status", "title"]],
        use_container_width=True,
        hide_index=True,
    )

    daily = task_df.groupby("task_date", as_index=False)["planned_hours"].sum()
    fig = px.bar(daily, x="task_date", y="planned_hours", title="Daily Planned Hours")
    st.plotly_chart(fig, use_container_width=True)

    pending = task_df[task_df["status"] == "pending"]
    if not pending.empty:
        st.markdown("#### Update Task Status")
        selected_id = st.selectbox(
            "Pending Task ID",
            pending["id"].tolist(),
            format_func=lambda task_id: f"Task #{task_id}",
        )
        new_status = st.radio("Set status", ["completed", "missed"], horizontal=True)
        if st.button("Apply Status Update"):
            _, patch_err = api_call("PATCH", base_url, f"/tasks/{selected_id}/status", json={"status": new_status})
            if patch_err:
                st.error(f"Status update failed: {patch_err}")
            else:
                st.success(f"Task #{selected_id} marked as {new_status}.")

    st.markdown("#### Export Schedule")
    pdf_data, pdf_err = api_call("GET", base_url, "/export/schedule.pdf")
    if pdf_err:
        st.info("PDF export available once schedule has upcoming tasks.")
    else:
        st.download_button(
            label="Download Schedule PDF",
            data=pdf_data,
            file_name="study_schedule.pdf",
            mime="application/pdf",
        )


def progress_tab(base_url: str) -> None:
    st.subheader("Progress Tracker")
    progress, err = api_call("GET", base_url, "/progress")
    if err:
        st.error(f"Unable to load progress: {err}")
        return

    col1, col2 = st.columns(2)
    col1.metric("Overall Completion", f"{progress['overall_completion_pct']}%")
    col2.metric("Study Streak", f"{progress['streak_days']} day(s)")

    subjects = progress.get("subjects", [])
    if not subjects:
        st.info("No subjects available yet.")
        return

    for subj in subjects:
        st.write(
            f"**{subj['subject_name']}** - {subj['completion_pct']}% "
            f"({subj['completed_hours']}h / {subj['total_hours']}h)"
        )
        st.progress(min(100, max(0, subj["completion_pct"])) / 100)

    df = pd.DataFrame(subjects)
    fig = px.bar(
        df,
        x="subject_name",
        y="completion_pct",
        color="completion_pct",
        title="Completion % by Subject",
        range_y=[0, 100],
    )
    st.plotly_chart(fig, use_container_width=True)

    fig2 = px.pie(
        df,
        names="subject_name",
        values="pending_hours",
        title="Pending Hours by Subject",
    )
    st.plotly_chart(fig2, use_container_width=True)


def quiz_tab(base_url: str) -> None:
    st.subheader("Quiz Generator")
    col1, col2, col3 = st.columns([1, 1, 0.7])
    subject = col1.text_input("Subject", value="Mathematics")
    topic = col2.text_input("Topic", value="Calculus Basics")
    count = col3.number_input("Questions", min_value=3, max_value=15, value=5, step=1)

    if st.button("Generate Quiz", type="primary"):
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

        if st.button("Submit Quiz"):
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
        hist_df = pd.DataFrame(history)
        st.dataframe(hist_df, use_container_width=True, hide_index=True)


def main() -> None:
    st.title("AI Study Planner (Smart Scheduler)")
    st.caption("FastAPI + AI scheduling + dynamic adjustment + quizzes + progress insights.")

    with st.sidebar:
        st.header("Settings")
        base_url = st.text_input("Backend API URL", "http://localhost:8000")
        dark_mode = st.toggle("Dark Mode", value=True)
        if st.button("Refresh Notifications"):
            st.rerun()
        st.markdown("Use `uvicorn backend.main:app --reload` to run API.")

    apply_theme(dark_mode)
    render_notifications(base_url)

    tab1, tab2, tab3, tab4 = st.tabs(["Input Form", "Generated Timetable", "Progress Tracker", "Quiz Section"])
    with tab1:
        planner_tab(base_url)
    with tab2:
        timetable_tab(base_url)
    with tab3:
        progress_tab(base_url)
    with tab4:
        quiz_tab(base_url)


if __name__ == "__main__":
    main()
