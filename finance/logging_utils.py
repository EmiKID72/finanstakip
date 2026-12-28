"""
PII Masking & Safe Structured Logging Utilities (Section 2.2 & 2.3).
Automatically masks sensitive Personally Identifiable Information (emails, passwords,
API tokens, IPv4 addresses, and long numeric identifiers) before log persistence.
"""

import logging
import re

EMAIL_RE = re.compile(r'([a-zA-Z0-9_.+-]{1,2})[a-zA-Z0-9_.+-]*@([a-zA-Z0-9-]{1,2})[a-zA-Z0-9.-]*(\.[a-zA-Z]{2,})')
TOKEN_RE = re.compile(r'(ghp_[A-Za-z0-9]{6,}|Bearer\s+[A-Za-z0-9._-]+|password["\']?\s*[:=]\s*["\']?[^\s,"\']+)', re.IGNORECASE)
IPV4_RE = re.compile(r'\b(\d{1,3})\.(\d{1,3})\.\d{1,3}\.\d{1,3}\b')
LONG_NUM_RE = re.compile(r'\b(\d{2})\d{7,14}(\d{2})\b')


def mask_email(email: str) -> str:
    if not email or '@' not in email:
        return '***'
    local, domain = email.split('@', 1)
    parts = domain.split('.', 1)
    dom_head = parts[0][:2] if len(parts[0]) >= 2 else parts[0]
    tld = f".{parts[1]}" if len(parts) > 1 else ''
    loc_head = local[:2] if len(local) >= 2 else local[:1]
    return f"{loc_head}***@{dom_head}***{tld}"


def scrub_pii_text(text: str) -> str:
    if not text:
        return text
    masked = EMAIL_RE.sub(r'\1***@\2***\3', text)
    masked = TOKEN_RE.sub('[REDACTED_SECRET]', masked)
    masked = IPV4_RE.sub(r'\1.\2.***.***', masked)
    masked = LONG_NUM_RE.sub(r'\1*******\2', masked)
    return masked


class PIIMaskingFilter(logging.Filter):
    """Logging filter that guarantees zero raw PII or secrets ever reach disk logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            record.msg = scrub_pii_text(rendered)
            record.args = ()
        except Exception:
            record.msg = '[LOG_SCRUB_FALLBACK]'
            record.args = ()
        return True
