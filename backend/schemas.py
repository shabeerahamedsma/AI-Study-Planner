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


class MaterialTopicInput(BaseModel):
    title: str = Field(..., min_length=2, max_length=120)
    short_summary: str = Field(..., min_length=5, max_length=500)
    estimated_hours: float = Field(..., ge=0.5, le=40)
    complexity: float = Field(default=3.0, ge=1.0, le=5.0)
    word_count: int = Field(default=120, ge=10, le=10000)


class MaterialTopicOut(BaseModel):
    id: int
    material_id: int
    topic_order: int
    title: str
    short_summary: str
    estimated_hours: float
    complexity: float
    word_count: int


class MaterialTaskOut(BaseModel):
    id: int
    material_id: int
    topic_id: int
    task_date: date
    planned_hours: float
    status: TaskStatus
    priority: float
    topic_title: str
    material_name: str


class DayPlanItemOut(BaseModel):
    topic_id: int
    title: str
    hours: float
    status: TaskStatus


class DayPlanOut(BaseModel):
    date: date
    total_hours: float
    items: list[DayPlanItemOut]


class MaterialAnalyzeResponse(BaseModel):
    material_id: int
    material_name: str
    summary: str
    key_concepts: list[str]
    definitions: list[str]
    important_points: list[str]
    estimated_reading_minutes: int
    total_estimated_hours: float
    topics: list[MaterialTopicOut]
    day_wise_plan: list[DayPlanOut]


class MaterialRescheduleRequest(BaseModel):
    deadline: Optional[date] = None
    available_hours_per_day: Optional[float] = Field(default=None, ge=1, le=16)
    topics: Optional[list[MaterialTopicInput]] = None


class MaterialSummaryOut(BaseModel):
    id: int
    name: str
    source_type: str
    deadline: date
    available_hours_per_day: float
    total_estimated_hours: float
    created_at: datetime


class MaterialProgressItemOut(BaseModel):
    material_id: int
    material_name: str
    completed_hours: float
    pending_hours: float
    completion_pct: float
    deadline: date


class MaterialProgressOut(BaseModel):
    overall_completion_pct: float
    items: list[MaterialProgressItemOut]


class TimetableItemOut(BaseModel):
    source: Literal["planner", "material"]
    task_id: int
    task_date: date
    item_name: str
    title: str
    planned_hours: float
    status: TaskStatus
    priority: float
