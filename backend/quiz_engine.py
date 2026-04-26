import random
import re
from datetime import datetime
from uuid import uuid4

from .schemas import QuizQuestion


def _extract_keywords(subject: str, topic: str) -> list[str]:
    text = f"{subject} {topic}".lower()
    tokens = re.findall(r"[a-zA-Z][a-zA-Z0-9+#-]{2,}", text)
    stop = {
        "and",
        "for",
        "with",
        "the",
        "from",
        "into",
        "topic",
        "study",
        "about",
        "subject",
        "basics",
        "advanced",
    }
    unique = []
    for token in tokens:
        if token in stop:
            continue
        if token not in unique:
            unique.append(token)
    return unique[:8] or ["fundamentals"]


def _build_mcq(question_id: int, keyword: str, subject: str, rng: random.Random) -> QuizQuestion:
    distractors = [
        "improves readability only",
        "is unrelated to exam outcomes",
        "is optional and never needed",
        "applies only in edge cases",
    ]
    correct = f"supports core understanding of {keyword}"
    options = [correct] + rng.sample(distractors, k=3)
    rng.shuffle(options)
    return QuizQuestion(
        id=question_id,
        qtype="mcq",
        question=f"In {subject}, which statement best describes {keyword}?",
        options=options,
        answer=correct,
        explanation=f"{keyword.title()} is a central concept and should be understood in context.",
    )


def _build_short(question_id: int, keyword: str) -> QuizQuestion:
    return QuizQuestion(
        id=question_id,
        qtype="short",
        question=f"Explain {keyword} in 2-3 lines and mention one practical use.",
        answer=keyword,
        keywords=[keyword, "use", "example"],
        explanation=f"A strong answer defines {keyword} and provides a practical example.",
    )


def generate_quiz(subject: str, topic: str, num_questions: int) -> tuple[str, datetime, list[QuizQuestion]]:
    quiz_id = str(uuid4())
    generated_at = datetime.utcnow()

    keywords = _extract_keywords(subject, topic)
    rng = random.Random(f"{subject}:{topic}:{num_questions}")
    questions: list[QuizQuestion] = []

    mcq_count = max(1, num_questions // 2)
    short_count = num_questions - mcq_count

    for i in range(mcq_count):
        keyword = keywords[i % len(keywords)]
        questions.append(_build_mcq(i + 1, keyword, subject, rng))

    for i in range(short_count):
        keyword = keywords[(i + mcq_count) % len(keywords)]
        questions.append(_build_short(mcq_count + i + 1, keyword))

    return quiz_id, generated_at, questions


def evaluate_quiz(questions: list[dict], answers: list[str]) -> tuple[float, int, float, list[str]]:
    max_score = len(questions)
    score = 0.0
    feedback: list[str] = []

    for idx, question in enumerate(questions):
        answer = answers[idx].strip() if idx < len(answers) else ""
        qtype = question["qtype"]
        correct = question["answer"]

        if qtype == "mcq":
            if answer.lower() == correct.lower():
                score += 1
                feedback.append(f"Q{idx + 1}: Correct.")
            else:
                feedback.append(f"Q{idx + 1}: Incorrect. Expected: {correct}.")
            continue

        normalized = answer.lower()
        keywords = [k.lower() for k in question.get("keywords", [])]
        matched = sum(1 for k in keywords if k in normalized)
        if matched >= 2 or correct.lower() in normalized:
            score += 1
            feedback.append(f"Q{idx + 1}: Good short answer.")
        elif matched == 1 and len(normalized.split()) >= 6:
            score += 0.5
            feedback.append(f"Q{idx + 1}: Partial credit.")
        else:
            feedback.append(f"Q{idx + 1}: Needs more detail and key terms.")

    percentage = round((score / max_score) * 100, 2) if max_score else 0.0
    return score, max_score, percentage, feedback
