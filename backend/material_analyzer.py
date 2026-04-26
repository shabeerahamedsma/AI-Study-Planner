import io
import math
import re
from collections import Counter
from typing import Any

from pypdf import PdfReader


STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "in",
    "into",
    "is",
    "it",
    "its",
    "of",
    "on",
    "or",
    "that",
    "the",
    "this",
    "to",
    "with",
    "was",
    "were",
    "will",
    "can",
    "you",
    "your",
    "their",
    "they",
    "them",
    "we",
    "our",
}


def _decode_text_bytes(content: bytes) -> str:
    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="ignore")


def extract_text_from_material(text_input: str, file_name: str | None, file_bytes: bytes | None) -> tuple[str, str]:
    text_input = (text_input or "").strip()
    if text_input:
        return text_input, "text"

    if not file_bytes:
        return "", "none"

    ext = ""
    if file_name and "." in file_name:
        ext = file_name.rsplit(".", 1)[-1].lower()

    if ext == "pdf":
        reader = PdfReader(io.BytesIO(file_bytes))
        pages = [(page.extract_text() or "") for page in reader.pages]
        return "\n".join(pages).strip(), "pdf"

    return _decode_text_bytes(file_bytes).strip(), "notes_file"


def clean_text(raw_text: str) -> str:
    text = raw_text.replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_sentences(text: str) -> list[str]:
    if not text.strip():
        return []
    parts = re.split(r"(?<=[.!?])\s+", text)
    return [p.strip() for p in parts if p.strip()]


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z][a-zA-Z0-9-]{2,}", text.lower())


def _keyword_scores(text: str) -> Counter:
    tokens = [t for t in _tokenize(text) if t not in STOPWORDS]
    return Counter(tokens)


def summarize_text(text: str, max_sentences: int = 5) -> str:
    sentences = split_sentences(text)
    if not sentences:
        return ""
    if len(sentences) <= max_sentences:
        return " ".join(sentences)

    keyword_freq = _keyword_scores(text)
    scored: list[tuple[int, float]] = []
    for idx, sentence in enumerate(sentences):
        words = _tokenize(sentence)
        if not words:
            continue
        score = sum(keyword_freq.get(w, 0) for w in words) / max(1, len(words))
        if any(marker in sentence.lower() for marker in ("important", "key", "must", "remember")):
            score += 1.3
        scored.append((idx, score))

    scored.sort(key=lambda x: x[1], reverse=True)
    chosen = sorted(idx for idx, _ in scored[:max_sentences])
    return " ".join(sentences[i] for i in chosen)


def extract_key_concepts(text: str, top_n: int = 10) -> list[str]:
    freq = _keyword_scores(text)
    concepts: list[str] = []
    for token, _ in freq.most_common(top_n * 3):
        if len(token) < 4:
            continue
        if token not in concepts:
            concepts.append(token)
        if len(concepts) == top_n:
            break
    return concepts


def extract_definitions(sentences: list[str], cap: int = 8) -> list[str]:
    patterns = [
        r"\b[A-Za-z][A-Za-z0-9\s-]{2,30}\s+(is|are)\s+",
        r"\b[A-Za-z][A-Za-z0-9\s-]{2,30}\s+(refers to|means|defined as)\s+",
    ]
    found: list[str] = []
    for sentence in sentences:
        s = sentence.strip()
        if len(s) > 220:
            continue
        if any(re.search(p, s, flags=re.IGNORECASE) for p in patterns):
            found.append(s)
        if len(found) >= cap:
            break
    return found


def extract_important_points(text: str, sentences: list[str], cap: int = 10) -> list[str]:
    points: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"^[-*•]\s+", stripped):
            points.append(re.sub(r"^[-*•]\s+", "", stripped))
        if len(points) >= cap:
            return points[:cap]

    markers = ("important", "key", "must", "critical", "note", "exam")
    for sentence in sentences:
        if any(m in sentence.lower() for m in markers):
            points.append(sentence.strip())
        if len(points) >= cap:
            break
    return points[:cap]


def _is_heading(line: str) -> bool:
    stripped = line.strip()
    if len(stripped) < 4 or len(stripped.split()) > 12:
        return False
    if stripped.endswith("."):
        return False
    if re.match(r"^[A-Za-z0-9][A-Za-z0-9\s:().,\-]+$", stripped):
        alpha_ratio = sum(ch.isalpha() for ch in stripped) / max(1, len(stripped))
        return alpha_ratio > 0.55
    return False


def _complexity_score(text: str) -> float:
    words = _tokenize(text)
    if not words:
        return 1.0
    long_ratio = sum(1 for w in words if len(w) >= 8) / len(words)
    sentence_lengths = [len(_tokenize(s)) for s in split_sentences(text) if s.strip()]
    avg_sentence_len = (sum(sentence_lengths) / len(sentence_lengths)) if sentence_lengths else 12
    symbol_density = len(re.findall(r"[=<>+\-/*]", text)) / max(1, len(words))
    score = 1.0 + (avg_sentence_len / 25) + (long_ratio * 3.2) + (symbol_density * 8)
    return round(min(5.0, max(1.0, score)), 2)


def _topic_title_from_segment(segment: str, idx: int) -> str:
    sentence = split_sentences(segment)
    if sentence:
        raw = re.sub(r"[^A-Za-z0-9\s-]", "", sentence[0]).strip()
        words = raw.split()[:6]
        if len(words) >= 2:
            return " ".join(words).title()
    return f"Topic {idx}"


def _chunk_paragraphs(paragraphs: list[str], target_words: int = 170) -> list[str]:
    chunks: list[str] = []
    buffer: list[str] = []
    count = 0
    for para in paragraphs:
        words = len(_tokenize(para))
        if words == 0:
            continue
        if count + words > target_words and buffer:
            chunks.append("\n".join(buffer).strip())
            buffer = [para]
            count = words
        else:
            buffer.append(para)
            count += words
    if buffer:
        chunks.append("\n".join(buffer).strip())
    return chunks


def segment_topics(text: str) -> list[dict[str, Any]]:
    lines = [line.rstrip() for line in text.splitlines()]
    heading_indices = [idx for idx, line in enumerate(lines) if _is_heading(line)]
    segments: list[tuple[str, str]] = []

    if len(heading_indices) >= 2:
        for pos, start_idx in enumerate(heading_indices):
            end_idx = heading_indices[pos + 1] if pos + 1 < len(heading_indices) else len(lines)
            title = lines[start_idx].strip()
            body = "\n".join(lines[start_idx + 1 : end_idx]).strip()
            if len(_tokenize(body)) >= 30:
                segments.append((title, body))

    if not segments:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        if len(paragraphs) >= 2:
            chunks = _chunk_paragraphs(paragraphs)
            for idx, chunk in enumerate(chunks, start=1):
                segments.append((_topic_title_from_segment(chunk, idx), chunk))
        else:
            sentences = split_sentences(text)
            chunk_size = 8
            for idx in range(0, len(sentences), chunk_size):
                block = " ".join(sentences[idx : idx + chunk_size]).strip()
                if len(_tokenize(block)) < 25:
                    continue
                segments.append((_topic_title_from_segment(block, (idx // chunk_size) + 1), block))

    topics: list[dict[str, Any]] = []
    for idx, (title, body) in enumerate(segments, start=1):
        words = len(_tokenize(body))
        if words < 20:
            continue
        complexity = _complexity_score(body)
        estimated_hours = max(0.5, (words / 220) * (0.85 + complexity * 0.28))
        topic_summary = summarize_text(body, max_sentences=2)
        topics.append(
            {
                "order": idx,
                "title": title[:100],
                "short_summary": topic_summary,
                "word_count": words,
                "complexity": round(complexity, 2),
                "estimated_hours": round(estimated_hours, 1),
            }
        )

    if not topics:
        complexity = _complexity_score(text)
        words = len(_tokenize(text))
        topics = [
            {
                "order": 1,
                "title": "Complete Study Material",
                "short_summary": summarize_text(text, max_sentences=3),
                "word_count": words,
                "complexity": round(complexity, 2),
                "estimated_hours": round(max(1.0, (words / 220) * (0.9 + complexity * 0.25)), 1),
            }
        ]
    return topics


def analyze_material_text(text: str) -> dict[str, Any]:
    cleaned = clean_text(text)
    sentences = split_sentences(cleaned)
    summary = summarize_text(cleaned, max_sentences=5)
    key_concepts = extract_key_concepts(cleaned, top_n=10)
    definitions = extract_definitions(sentences, cap=8)
    important_points = extract_important_points(cleaned, sentences, cap=10)
    topics = segment_topics(cleaned)

    return {
        "cleaned_text": cleaned,
        "summary": summary,
        "key_concepts": key_concepts,
        "definitions": definitions,
        "important_points": important_points,
        "topics": topics,
    }


def format_daywise_plan(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    days: dict[str, dict[str, Any]] = {}
    for task in tasks:
        day = str(task["task_date"])
        days.setdefault(day, {"date": day, "total_hours": 0.0, "items": []})
        days[day]["total_hours"] += float(task["planned_hours"])
        days[day]["items"].append(
            {
                "topic_id": int(task["topic_id"]),
                "title": task["topic_title"],
                "hours": round(float(task["planned_hours"]), 2),
                "status": task["status"],
            }
        )

    ordered = []
    for day in sorted(days.keys()):
        payload = days[day]
        payload["total_hours"] = round(payload["total_hours"], 2)
        ordered.append(payload)
    return ordered


def estimate_total_hours_from_topics(topics: list[dict[str, Any]]) -> float:
    return round(sum(float(t["estimated_hours"]) for t in topics), 2)


def compute_reading_time_minutes(text: str) -> int:
    words = len(_tokenize(text))
    return max(1, math.ceil(words / 200 * 60))
