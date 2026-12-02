import re
from dataclasses import dataclass


@dataclass(frozen=True)
class RiskResult:
    triggered: bool
    reason: str | None = None
    matched_phrase: str | None = None


# Ordered by severity: each entry is (reason_label, regex_pattern)
_RISK_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "legal_or_fraud_threat",
        re.compile(
            r"\b(consumer court|police|fraud|scam|lawyer|legal notice|filing a complaint)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "double_deduction",
        re.compile(
            r"\b(deducted twice|charged twice|debited twice|double charge|double deduction|paise do baar)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "payment_dispute",
        re.compile(
            r"\b(upi|refund now|chargeback)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "human_requested",
        re.compile(
            r"\b(talk to human|speak to human|real agent|human agent|real person)\b",
            re.IGNORECASE,
        ),
    ),
]


def evaluate_risk(text: str) -> RiskResult:
    """
    Check raw customer text BEFORE calling any LLM.
    Returns RiskResult(triggered=True, reason=...) if a human must take over immediately.
    """
    for reason, pattern in _RISK_RULES:
        match = pattern.search(text)
        if match:
            return RiskResult(
                triggered=True,
                reason=reason,
                matched_phrase=match.group(0).lower(),
            )
    return RiskResult(triggered=False)