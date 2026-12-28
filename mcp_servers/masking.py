"""Hide secrets and personal data in tool results, and drop characters people cannot see.

Patterns catch known shapes only. Names, street addresses and free-form secrets get through.
"""

import re

# Never touched: evidence must keep its exact ID, and these are made by us or by git.
IDS = {
    "log_id",
    "example_log_id",
    "evidence_id",
    "deploy_id",
    "commit",
    "passage_id",
    "trace_id",
    "span_id",
}
# Zero-width characters, direction overrides, tags and controls can hide text from a reviewer.
INVISIBLE = re.compile(
    "[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u00ad\u200b-\u200f\u2028-\u202e"
    "\u2060-\u2069\ufeff\U000e0000-\U000e007f]"
)
_NAME = (
    r"[\w-]*(?:password|passwd|passphrase|secret|api[_-]?key|private[_-]?key|access[_-]?key"
    r"|(?<![a-z])token|authorization|cookie|session[_-]?id)"
)
_QUOTE = r"(?:\\*[\"'])?"
PATTERNS = [
    (
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*-----|\Z)", re.S),
        "[secret hidden]",
    ),
    (re.compile(r"(?<=://)[^\s/@\"']+:[^\s/\"']+(?=@)"), "[secret hidden]"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[\w.~+/=-]{8,}"), r"\1 [secret hidden]"),
    (
        re.compile(
            r"\b(?:sk-[\w-]{16,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|lsv2_\w{16,}|xox[a-z]-[\w-]{10,}"
            r"|AKIA[0-9A-Z]{16}|AIza[\w-]{30,}|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*)"
        ),
        "[secret hidden]",
    ),
    (
        re.compile(
            rf"(?i)({_NAME}{_QUOTE}\s*[:=]\s*{_QUOTE})(?!\[secret|(?:bearer|basic)\s)"
            r"[^\s\"'\\,;&}\]]+"
        ),
        r"\1[secret hidden]",
    ),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[email hidden]"),
    (re.compile(r"(?<![\w.:+])\+\d(?:[ .()-]?\d){8,13}(?![\w:])"), "[phone hidden]"),
]
CARD = re.compile(r"(?<![\w.-])[2-6](?:[ -]?\d){12,18}(?![\w.-])")


def mask(text: str) -> str:
    text = INVISIBLE.sub("", text)
    for pattern, replacement in PATTERNS:
        text = pattern.sub(replacement, text)
    return CARD.sub(lambda m: "[card hidden]" if _is_card(m[0]) else m[0], text)


def mask_all(value):
    """Mask every text in a JSON value, except IDs."""
    if isinstance(value, str):
        return mask(value)
    if isinstance(value, list):
        return [mask_all(v) for v in value]
    if isinstance(value, dict):
        return {k: v if k in IDS else mask_all(v) for k, v in value.items()}
    return value


def _is_card(text: str) -> bool:
    """The Luhn check, which most other long numbers fail."""
    digits = [int(c) for c in text if c.isdigit()][::-1]
    doubled = [sum(divmod(2 * d, 10)) for d in digits[1::2]]
    return (sum(digits[::2]) + sum(doubled)) % 10 == 0
