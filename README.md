# AI Study Planner (Smart Scheduler)

Production-ready AI Study Planner with FastAPI backend, Streamlit dashboard, SQLite persistence, smart scheduling, dynamic rescheduling, progress analytics, quiz generation, deadline notifications, dark mode, PDF export, and streak tracking.

## Features

### 1) Smart Input
- Add subjects/topics
- Set deadline per subject
- Set available study hours/day
- Optional difficulty and estimated hours

### 2) AI Scheduler
- Generates optimized daily timetable
- Prioritizes by urgency + difficulty + remaining effort
- Balances workload to reduce burnout (weekend and per-subject caps)
- Regenerate schedule anytime

### 3) Dynamic Adjustment
- Mark tasks as missed/completed
- Missed tasks auto-trigger rescheduling
- Auto-adjust endpoint marks overdue pending tasks and rebuilds plan

### 4) Progress Tracker
- Completed vs pending hours
- Percentage completion per subject
- Overall progress + subject-wise charts
- Study streak tracking

### 5) Quiz Generator
- Generate quiz from subject/topic
- MCQ + short-answer questions
- Submit answers for scoring and feedback
- Quiz history stored in SQLite

### 6) Notifications
- Upcoming deadline alerts
- Incomplete-task reminders
- Daily pending-work reminders

### Bonus
- Dark mode UI
- Export schedule as PDF
- Daily streak tracking

## Tech Stack
- Backend: FastAPI
- Frontend: Streamlit
- Storage: SQLite
- AI/NLP strategy: rule-based scheduling + quiz engine (LLM-ready fallback architecture)

## Project Structure
```text
AI-Study-Planner/
├─ backend/
│  ├─ __init__.py
│  ├─ main.py
│  ├─ schemas.py
│  ├─ scheduler.py
│  ├─ quiz_engine.py
│  └─ storage.py
├─ frontend/
│  └─ app.py
├─ data/
│  ├─ .gitkeep
│  └─ exports/
├─ .env.example
├─ .gitignore
├─ requirements.txt
└─ README.md
```

## Setup

1. Create virtual environment and install dependencies:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. Run backend API:
```powershell
uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

3. Run frontend dashboard (new terminal):
```powershell
streamlit run frontend/app.py --server.port 8503
```

4. Open frontend:
- `http://localhost:8503`

## API Overview
- `POST /planner/configure` - save subjects/settings and generate schedule
- `POST /scheduler/regenerate` - regenerate current schedule
- `POST /scheduler/auto-adjust` - mark overdue pending tasks as missed + reschedule
- `GET /tasks` - fetch tasks by date range
- `PATCH /tasks/{task_id}/status` - update task status
- `GET /progress` - progress summary + streak
- `GET /notifications` - deadlines/reminders/alerts
- `POST /quiz/generate` - generate quiz
- `POST /quiz/{quiz_id}/submit` - evaluate quiz
- `GET /quiz/history` - list past attempts
- `GET /export/schedule.pdf` - download upcoming schedule PDF

## Screenshot Placeholders
- `docs/screenshots/dashboard.png`
- `docs/screenshots/timetable.png`
- `docs/screenshots/progress.png`
- `docs/screenshots/quiz.png`

## GitHub Push Instructions

```bash
git init
git add .
git commit -m "Initial commit - AI Study Planner"
```

Authenticate without password:

Option A (recommended):
```bash
gh auth login
```

Option B (PAT):
- Use GitHub username + Personal Access Token when Git prompts for credentials.

Then push:
```bash
git branch -M main
git remote add origin https://github.com/shabeerahamedsma/AI-Study-Planner.git
git push -u origin main
```
