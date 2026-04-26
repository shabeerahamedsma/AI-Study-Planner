from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


TaskStatus = Literal["pending", "completed", "missed"]


class SubjectInput(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    deadline: date
    difficulty: int = Field(default=3, ge=1, le=5)
    estimated_hours: Optional[float] = Field(default=None, ge=1, le=300)


class PlannerConfigRequest(BaseModel):
    available_hours_per_day: float = Field(..., ge=1, le=16)
    subjects: list[SubjectInput] = Field(..., min_length=1)


class SubjectOut(BaseModel):
    id: int
    name: str
    deadline: date
    difficulty: int
    total_hours: float


class TaskOut(BaseModel):
    id: int
    subject_id: int
    subject_name: str
    task_date: date
    planned_hours: float
    status: TaskStatus
    title: str
    priority: float


class TaskStatusUpdateRequest(BaseModel):
    status: TaskStatus


class ProgressSubjectOut(BaseModel):
    subject_id: int
    subject_name: str
    completed_hours: float
    pending_hours: float
    total_hours: float
    completion_pct: float
    deadline: date


class ProgressSummaryOut(BaseModel):
    overall_completion_pct: float
    streak_days: int
    subjects: list[ProgressSubjectOut]


class QuizQuestion(BaseModel):
    id: int
    qtype: Literal["mcq", "short"]
    question: str
    options: list[str] = Field(default_factory=list)
    answer: str
    keywords: list[str] = Field(default_factory=list)
    explanation: str = ""


class QuizGenerateRequest(BaseModel):
    subject: str = Field(..., min_length=1, max_length=120)
    topic: str = Field(..., min_length=1, max_length=200)
    num_questions: int = Field(default=5, ge=3, le=15)


class QuizGenerateResponse(BaseModel):
    quiz_id: str
    subject: str
    topic: str
    generated_at: datetime
    questions: list[QuizQuestion]


class QuizSubmitRequest(BaseModel):
    answers: list[str]


class QuizSubmitResponse(BaseModel):
    score: float
    max_score: int
    percentage: float
    feedback: list[str]


class NotificationOut(BaseModel):
    level: Literal["info", "warning", "error"]
    message: str
