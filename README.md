# AI Study Planner (Smart Scheduler)

AI Study Planner with FastAPI backend and Streamlit dashboard.  
It now includes a full **Study Material Analyzer + Topic-Based Scheduling** workflow.

## Features

### 1) Smart Planner Input
- Add subjects/topics
- Set deadlines per subject
- Set available study hours/day
- Optional difficulty and estimated hours

### 2) Smart Scheduler
- Optimized daily timetable generation
- Prioritization by urgency, difficulty, and remaining effort
- Workload balancing to reduce burnout
- Manual regeneration and auto-adjust

### 3) Study Material Analyzer (New)
- Accepts:
  - text paste
  - PDF upload
  - notes file upload (`.txt`, `.md`)
- Extracts and cleans text
- Generates structured summary:
  - concise summary
  - key concepts
  - definitions
  - important points
- Splits material into logical topics/subtopics
- Estimates study time per topic

### 4) Topic-Based Smart Scheduling (New)
- Inputs:
  - material deadline
  - available hours/day
- Assigns topics across days until deadline
- Prioritizes difficult/heavy topics earlier
- Keeps workload balanced and avoids overload
- Supports editing topics and regenerating schedule

### 5) Dynamic Adjustment
- Mark planner or material tasks as completed/missed
- Missed tasks are automatically rescheduled
- Auto-adjust endpoint recalculates both planner and material schedules

### 6) Progress + Notifications
- Progress per subject and per material
- Completion percentages and charts
- Daily reminders and upcoming deadline alerts
- Study streak tracking

### 7) Quiz Generator
- AI-style rule-based MCQ + short-answer quiz generation
- Scoring and feedback
- Quiz history storage in SQLite

### Bonus
- Dark mode UI
- Combined schedule PDF export

## Tech Stack
- Backend: FastAPI
- Frontend: Streamlit
- Storage: SQLite
- NLP: rule-based summarization + topic extraction + scheduling heuristics
- PDF parsing: `pypdf`

## Project Structure
```text
AI-Study-Planner/
├─ backend/
│  ├─ __init__.py
│  ├─ main.py
│  ├─ schemas.py
│  ├─ scheduler.py
│  ├─ topic_scheduler.py
│  ├─ material_analyzer.py
│  ├─ quiz_engine.py
│  └─ storage.py
├─ frontend/
│  └─ app.py
├─ data/
│  ├─ .gitkeep
│  └─ exports/
├─ docs/
│  └─ screenshots/
│     └─ .gitkeep
├─ .env.example
├─ .gitignore
├─ requirements.txt
└─ README.md
```

## Setup

1. Install dependencies:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. Start backend:
```powershell
python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

3. Start frontend (new terminal):
```powershell
python -m streamlit run frontend/app.py --server.port 8503
```

4. Open dashboard:
- `http://localhost:8503`

## Study Material Analyzer Usage

1. Open **Upload Study Material** tab.
2. Enter:
   - material name
   - deadline
   - available hours/day
3. Provide content by either:
   - pasting text
   - uploading PDF
   - uploading notes file
4. Click **Analyze Material & Generate Topic Schedule**.
5. Review:
   - summary
   - key concepts / definitions / important points
   - topic breakdown with estimated hours
   - day-wise plan
6. Edit topics in the table and click **Regenerate Topic Schedule from Edited Topics**.

## Example Input
- Material name: `Operating Systems Chapter 3`
- Deadline: `2026-05-05`
- Hours/day: `3`
- Input: chapter text or uploaded `os_ch3.pdf`

## Example Output

Summary:
- High-level summary of chapter content
- Key concepts and definitions

Topics:
- Topic 1: Process Scheduling (2.0h)
- Topic 2: Context Switching (1.5h)
- Topic 3: Scheduling Algorithms (2.5h)

Day-wise plan:
- Day 1: Topic 3 (2h), Topic 2 (1h)
- Day 2: Topic 1 (2h), Topic 2 (0.5h)
- Day 3: Topic 3 (0.5h)

## Main API Endpoints
- `POST /planner/configure`
- `POST /scheduler/regenerate`
- `POST /scheduler/auto-adjust`
- `GET /timetable/combined`
- `PATCH /tasks/{task_id}/status`
- `PATCH /materials/tasks/{task_id}/status`
- `POST /materials/analyze`
- `PUT /materials/{material_id}/reschedule`
- `GET /materials/{material_id}`
- `GET /materials/progress`
- `GET /notifications`
- `POST /quiz/generate`
- `POST /quiz/{quiz_id}/submit`
- `GET /quiz/history`
- `GET /export/schedule.pdf`

## Screenshot Placeholders
- `docs/screenshots/dashboard.png`
- `docs/screenshots/material-analysis.png`
- `docs/screenshots/timetable.png`
- `docs/screenshots/progress.png`
- `docs/screenshots/quiz.png`

## GitHub Notes

Commit message for this feature:
```bash
git commit -m "Added AI study material analyzer and smart topic scheduler"
```

Push flow:
```bash
git init
git add .
git commit -m "Added AI study material analyzer and smart topic scheduler"
git branch -M main
git remote add origin https://github.com/shabeerahamedsma/AI-Study-Planner.git
git push -u origin main
```

Authentication without password:
- `gh auth login`
- or GitHub username + Personal Access Token
