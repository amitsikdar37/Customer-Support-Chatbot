import json
import re
from dataclasses import dataclass
import redis.asyncio as redis
from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerResult

# Exact pattern templates for Indian PII and Order IDs
PATTERNS = {
    # Matches +91-9876543210, +91 9876543210, 09876543210, or 9876543210
    # (?<!\d) ensures we don't accidentally match inside a longer 12-digit Aadhaar number
    "IN_PHONE": r"(?<!\d)(?:\+91[\-\s]?|0)?[6-9]\d{9}\b",
    # Matches Indian PAN card format: 5 letters + 4 digits + 1 letter (e.g., ABCDE1234F)
    "IN_PAN": r"\b[A-Z]{5}[0-9]{4}[A-Z]\b",
    # Matches 12-digit Aadhaar (cannot start with 0 or 1), with optional spaces/dashes
    "IN_AADHAAR": r"\b[2-9]{1}[0-9]{3}[\s\-]?[0-9]{4}[\s\-]?[0-9]{4}\b",
    # Matches UPI IDs like rahul@okhdfcbank, (?!\.) prevents matching the start of emails like rahul@gmail.com
    "IN_UPI": r"\b[a-zA-Z0-9.\-_]{2,256}@[a-zA-Z]{2,64}(?!\.)\b",
    # Matches #4821, order 4821, Order ID: 4821 (4 to 8 digits)
    "ORDER_ID": r"(?i)(?:#|order\s*(?:id|no|number)?\s*[:#\-]?\s*)(\d{4,8})\b",
}

ENTITY_TAG_PREFIX = {
    "IN_PHONE": "PHONE",
    "EMAIL_ADDRESS": "EMAIL",
    "IN_PAN": "PAN",
    "IN_AADHAAR": "AADHAAR",
    "IN_UPI": "UPI",
    "ORDER_ID": "ORDER",
}

TARGET_ENTITIES = list(ENTITY_TAG_PREFIX.keys())
EMAIL_DOMAINS = {"gmail", "yahoo", "outlook", "hotmail", "icloud", "protonmail", "live"}


@dataclass
class ScrubResult:
    redacted_text: str
    vault_map: dict[str, str]
    entity_types: list[str]
    pii_count: int


def _build_analyzer() -> AnalyzerEngine:
    """Create a local Presidio engine with our custom Indian PII detectors."""
    analyzer = AnalyzerEngine()
    for entity_name, regex in PATTERNS.items():
        recognizer = PatternRecognizer(
            supported_entity=entity_name,
            patterns=[Pattern(name=entity_name.lower(), regex=regex, score=0.95)],
        )
        analyzer.registry.add_recognizer(recognizer)
    return analyzer


# Build once at import time so every message doesn't reload spaCy from disk
_ANALYZER = _build_analyzer()


def _deduplicate_overlaps(results: list[RecognizerResult], text: str) -> list[RecognizerResult]:
    """
    If two detectors match overlapping parts of the text, keep the better/longer match.
    Also prevents common email handles from being mislabeled as UPI IDs.
    """
    filtered: list[RecognizerResult] = []
    for res in results:
        if res.entity_type == "IN_UPI":
            handle = text[res.start : res.end].split("@")[-1].lower()
            if handle in EMAIL_DOMAINS:
                continue
        filtered.append(res)

    # Sort longest match first (and higher confidence score first)
    filtered.sort(key=lambda r: (-(r.end - r.start), -r.score, r.start))

    chosen: list[RecognizerResult] = []
    for candidate in filtered:
        overlaps = any(
            not (candidate.end <= kept.start or candidate.start >= kept.end)
            for kept in chosen
        )
        if not overlaps:
            chosen.append(candidate)

    # Sort left-to-right so numbering ([PHONE_1], [PHONE_2]) reads naturally
    chosen.sort(key=lambda r: r.start)
    return chosen


def scrub_text(text: str) -> ScrubResult:
    """Detect Indian PII & Order IDs locally and replace them with numbered tokens."""
    raw_results = _ANALYZER.analyze(
        text=text,
        language="en",
        entities=TARGET_ENTITIES,
    )
    matches = _deduplicate_overlaps(raw_results, text)

    counters: dict[str, int] = {}
    vault_map: dict[str, str] = {}
    entity_types: list[str] = []

    parts: list[str] = []
    cursor = 0

    for match in matches:
        parts.append(text[cursor : match.start])
        raw_value = text[match.start : match.end]

        prefix = ENTITY_TAG_PREFIX[match.entity_type]
        counters[prefix] = counters.get(prefix, 0) + 1
        token = f"[{prefix}_{counters[prefix]}]"

        # For ORDER_ID (like "#4821"), store just the digits ("4821") in the vault
        if match.entity_type == "ORDER_ID":
            digit_match = re.search(r"(\d{4,8})$", raw_value)
            stored_value = digit_match.group(1) if digit_match else raw_value
        else:
            stored_value = raw_value

        vault_map[token] = stored_value
        entity_types.append(match.entity_type)
        parts.append(token)
        cursor = match.end

    parts.append(text[cursor:])
    redacted_text = "".join(parts)

    return ScrubResult(
        redacted_text=redacted_text,
        vault_map=vault_map,
        entity_types=entity_types,
        pii_count=len(matches),
    )


def count_leaked_pii(text: str) -> int:
    """Double-check text before sending to Gemini; must always return 0."""
    hits = _ANALYZER.analyze(text=text, language="en", entities=TARGET_ENTITIES)
    return len(_deduplicate_overlaps(hits, text))


async def save_to_vault(
    redis_client: redis.Redis,
    turn_id: str,
    vault_map: dict[str, str],
    ttl_seconds: int = 600,
) -> None:
    """Save token->real_value map in Redis with a mandatory 10-minute (600s) expiry."""
    if not vault_map:
        return
    await redis_client.set(f"vault:{turn_id}", json.dumps(vault_map), ex=ttl_seconds)


async def resolve_from_vault(
    redis_client: redis.Redis,
    turn_id: str,
    token: str,
) -> str | None:
    """Look up a single token (like '[ORDER_1]') from Redis without exposing it to Gemini."""
    raw = await redis_client.get(f"vault:{turn_id}")
    if not raw:
        return None
    vault_map: dict[str, str] = json.loads(raw)
    return vault_map.get(token)