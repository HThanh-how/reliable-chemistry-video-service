from dataclasses import dataclass
from typing import Protocol

from .content import Lesson, resolve_lesson


@dataclass(frozen=True)
class Classification:
    lesson: Lesson
    confidence: float
    reason: str
    classifier_version: str


class TopicClassifier(Protocol):
    def classify(self, query: str) -> Classification | None: ...


class RuleBasedChemistryClassifier:
    """Deterministic high-precision classifier for the reviewed challenge scope."""

    version = "chemistry-rules-v1"

    def classify(self, query: str) -> Classification | None:
        lesson = resolve_lesson(query)
        if not lesson:
            return None
        normalized = " ".join(query.lower().strip().rstrip("?.!").split())
        canonical = " ".join(lesson.canonical_query.lower().rstrip("?.!").split())
        exact = normalized == canonical
        return Classification(
            lesson=lesson,
            confidence=1.0 if exact else 0.95,
            reason="exact canonical query" if exact else "matched reviewed chemistry intent rule",
            classifier_version=self.version,
        )
