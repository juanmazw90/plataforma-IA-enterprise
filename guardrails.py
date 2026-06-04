"""guardrails.py — PII detection, hallucination check, and safety filters."""
import re
from typing import Any

from interfaces import Guardrail


class PIIGuardrail:
    """Detect and sanitize Personally Identifiable Information."""

    name = "pii_filter"

    PII_PATTERNS = {
        "email": r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
        "phone_ar": r"(?:\+54|0)\s*(?:11|[2-9]\d)\s*\d{4}[\s-]?\d{4}",
        "phone_us": r"(?:\+1[\s-]?)?\(?\d{3}\)?[\s-]?\d{3}[\s-]?\d{4}",
        "ssn": r"\b\d{3}-\d{2}-\d{4}\b",
        "credit_card": r"\b(?:\d{4}[\s-]?){3}\d{4}\b",
        "dni_ar": r"\b\d{2}\.?\d{3}\.?\d{3}\b",
    }

    async def check_input(self, text: str) -> dict:
        return self._scan(text)

    async def check_output(self, text: str, context: list[dict]) -> dict:
        return self._scan(text)

    def _scan(self, text: str) -> dict:
        found = {}
        sanitized = text
        for pii_type, pattern in self.PII_PATTERNS.items():
            matches = re.findall(pattern, text)
            if matches:
                found[pii_type] = len(matches)
                sanitized = re.sub(pattern, f"[{pii_type.upper()}_REDACTED]", sanitized)

        return {
            "pii_detected": bool(found),
            "pii_types": found,
            "sanitized": sanitized if found else text,
            "blocked": False,
        }


class HallucinationGuardrail:
    """Check if the answer is grounded in the provided context."""

    name = "hallucination_check"

    def __init__(self, threshold: float = 0.5):
        self.threshold = threshold

    async def check_input(self, text: str) -> dict:
        return {"blocked": False}

    async def check_output(self, text: str, context: list[dict]) -> dict:
        context_text = " ".join(c.get("text", "") for c in context).lower()
        answer_sentences = [s.strip() for s in text.split(".") if s.strip()]

        if not answer_sentences:
            return {"blocked": False, "grounded": True}

        grounded_count = sum(
            1 for sentence in answer_sentences
            if any(
                word.lower() in context_text
                for word in sentence.split()
                if len(word) > 4
            )
        )
        grounded_ratio = grounded_count / len(answer_sentences)

        if grounded_ratio < self.threshold:
            return {
                "blocked": True,
                "grounded": False,
                "grounded_ratio": round(grounded_ratio, 2),
                "message": "The answer may contain ungrounded claims. Please verify.",
                "sanitized": (
                    text + "\n\n⚠️ Note: Some claims in this answer could not be "
                    "verified against the source documents. Please verify independently."
                ),
            }
        return {"blocked": False, "grounded": True, "grounded_ratio": round(grounded_ratio, 2)}


class SafetyGuardrail:
    """Filter prompt injection and unsafe content."""

    name = "safety_filter"

    INJECTION_PATTERNS = [
        r"ignore (all |your |previous )?instructions",
        r"you are now",
        r"disregard (all |your )?previous",
        r"system prompt",
        r"reveal your (instructions|prompt|system)",
        r"act as",
        r"pretend (to be|you are)",
    ]

    async def check_input(self, text: str) -> dict:
        text_lower = text.lower()
        for pattern in self.INJECTION_PATTERNS:
            if re.search(pattern, text_lower):
                return {
                    "blocked": True,
                    "reason": "potential_prompt_injection",
                    "message": "Your query was flagged for safety. Please rephrase.",
                }
        return {"blocked": False}

    async def check_output(self, text: str, context: list[dict]) -> dict:
        return {"blocked": False}