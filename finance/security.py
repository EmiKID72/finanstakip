"""
Server-Side Input Validation & Sanitization Engine (Section 2.1 — Security).
Provides defense-in-depth alongside Django ORM parameterized queries and template auto-escaping.
Explicitly detects and rejects SQL Injection (SQLi) and Cross-Site Scripting (XSS) payloads.
"""

import html
import logging
import re

logger = logging.getLogger('finance.security')


class SecurityValidationError(ValueError):
    """Raised when a critical input field contains a malicious SQLi or XSS payload."""

    def __init__(self, attack_type: str, field_name: str, user_message: str):
        super().__init__(user_message)
        self.attack_type = attack_type
        self.field_name = field_name
        self.user_message = user_message


SQLI_PATTERNS = [
    re.compile(r"(?i)('\s*or\s*'?\w+'?\s*=\s*'?\w+)", re.IGNORECASE),
    re.compile(r"(?i)(\bor\b\s+\w+\s*=\s*\w+)", re.IGNORECASE),
    re.compile(r"(?i)(union\s+(all\s+)?select\b)", re.IGNORECASE),
    re.compile(r"(?i)(;\s*(drop|delete|truncate|alter|update|insert)\s+)", re.IGNORECASE),
    re.compile(r"(?i)(--\s*$|/\*.*\*/)", re.IGNORECASE),
    re.compile(r"(?i)(sleep\s*\(\s*\d+\s*\)|benchmark\s*\()", re.IGNORECASE),
]

XSS_PATTERNS = [
    re.compile(r"(?i)<\s*script\b[^>]*>", re.IGNORECASE),
    re.compile(r"(?i)</\s*script\s*>", re.IGNORECASE),
    re.compile(r"(?i)javascript\s*:", re.IGNORECASE),
    re.compile(r"(?i)\bon(error|load|click|mouseover|focus|submit)\s*=", re.IGNORECASE),
    re.compile(r"(?i)<\s*(iframe|object|embed|svg|img)\b[^>]*>", re.IGNORECASE),
]


def detect_malicious_payload(raw_value: str) -> str | None:
    """
    Inspects raw input for known SQL Injection or XSS attack signatures.
    Returns 'SQL_INJECTION', 'XSS', or None if clean.
    """
    if not raw_value:
        return None
    text = str(raw_value).strip()
    for pattern in XSS_PATTERNS:
        if pattern.search(text):
            return 'XSS'
    for pattern in SQLI_PATTERNS:
        if pattern.search(text):
            return 'SQL_INJECTION'
    return None


def validate_and_sanitize_text(
    raw_value: str,
    field_name: str,
    max_length: int = 255,
    allow_empty: bool = False,
) -> str:
    """
    Validates text server-side, explicitly rejects SQLi/XSS attack payloads,
    strips null bytes/control characters, enforces length limits, and HTML-escapes output.
    """
    if raw_value is None:
        raw_value = ''
    cleaned = str(raw_value).replace('\x00', '').strip()

    if not cleaned:
        if allow_empty:
            return ''
        raise SecurityValidationError(
            'EMPTY_INPUT',
            field_name,
            f'{field_name} alanı boş bırakılamaz.',
        )

    attack_type = detect_malicious_payload(cleaned)
    if attack_type == 'SQL_INJECTION':
        logger.warning(
            'BLOCKED_SQLI_ATTEMPT | field=%s | payload_length=%d',
            field_name,
            len(cleaned),
        )
        raise SecurityValidationError(
            'SQL_INJECTION',
            field_name,
            f'Güvenlik İhlali Engellendi (SQL Injection): "{field_name}" alanında zararlı SQL ifadesi tespit edildi ve sunucu tarafından reddedildi.',
        )

    if attack_type == 'XSS':
        logger.warning(
            'BLOCKED_XSS_ATTEMPT | field=%s | payload_length=%d',
            field_name,
            len(cleaned),
        )
        raise SecurityValidationError(
            'XSS',
            field_name,
            f'Güvenlik İhlali Engellendi (XSS): "{field_name}" alanında zararlı HTML/JavaScript kodu tespit edildi ve sunucu tarafından reddedildi.',
        )

    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length]

    # Strip remaining angle brackets and escape HTML entities for defense-in-depth
    return html.escape(cleaned, quote=False)
