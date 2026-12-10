"""Find and mask email addresses and phone numbers in free text.

Used by export_dataset.py (to build data/) and by verify.py (to check that nothing these patterns
find is left in the published files). Pattern-based and best effort: it finds what looks like an
email address or a phone number, not everything a person could use to reach someone.
"""

from __future__ import annotations

import re

PROVIDERS = r"gmail|googlemail|yahoo|ymail|hotmail|outlook|icloud|protonmail|proton|live|aol|msn"

# name@domain.tld, name@gmail (no ending), "name (at) domain (dot) com", "name at gmail dot com"
EMAIL_RE = re.compile(
    r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"
    rf"|[A-Za-z0-9._%+\-]+@(?:{PROVIDERS})\b"
    r"|[A-Za-z0-9._%+\-]+\s*[\[(]\s*at\s*[\])]\s*[A-Za-z0-9.\-]+\s*[\[(]\s*dot\s*[\])]\s*[A-Za-z]{2,}"
    rf"|[A-Za-z0-9._%+\-]+\s+at\s+(?:{PROVIDERS})\s+dot\s+[A-Za-z]{{2,}}",
    re.IGNORECASE,
)

# +92 300 1234567, +1-555-123-4567, + 57 300 1234567
_PLUS = re.compile(r"\+\s?\d[\d\s().\-]{6,18}\d")
# (555) 123-4567, 555-123-4567, 555.123.4567
_GROUPED = re.compile(r"(?<![\d.\-])\(?\d{3}\)?[\s.\-]\d{3}[\s.\-]\d{4}(?![\d\-])")
# 11 98765-4321 (Brazilian mobile)
_BR_MOBILE = re.compile(r"(?<![\d.\-/])\(?\d{2}\)?[\s.\-]9\d{4}[\s.\-]\d{4}(?![\d\-/])")
# 0301 0805047, 082-123456
_LEADING_ZERO = re.compile(r"(?<![\d.\-/])0\d{2,4}[\s\-]\d{6,8}(?![\d\-/])")
# wa.me/923001234567, ...?phone=923001234567
_LINK = re.compile(r"(?i)(?:wa\.me/|phone=)\+?(\d{8,15})")
# Any run of 9 to 15 digits (spaces, dots, dashes, brackets allowed inside): a phone number only
# when a word such as "whatsapp" or "contact" comes shortly before it.
_RUN = re.compile(r"(?<![\w.\-/#])\(?\d[\d\s().\-]{7,18}\d(?![\w/])")
_CUE = re.compile(
    r"(?i)(whats\s?app|\bcall(?:\s+(?:me|us))?\b|phone|mobile|\bcell\b|\btel\b|telephone|téléphone|telefon[eo]?"
    r"|\bcontact[oa]?(?:\s+(?:me|us|on|at))?\b|\bmessage\s+(?:me|us)\b|(?:^|[\n\r])\s*p\s*:"
    r"|text me|\breach(?:ed)?\s+(?:me|us|at)\b|\bsms\b|viber|telegram|wechat|zalo|\btlf\b)"
)
# ... unless what stands right before the digits says it is something else.
_NOT_A_PHONE = re.compile(r"(?i)(#|order|awb|tracking|ticket|case|\bid|sku|ref|invoice|variant|code|abn|cnpj|gst|nif|iva)\W{0,4}$")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2}[./-]\d{1,2}[./-]\d{2,4}")


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def phone_spans(text: str) -> list[tuple[int, int]]:
    """Character spans of what looks like a phone number, merged and in order."""
    spans: list[tuple[int, int]] = []
    for m in _PLUS.finditer(text):
        if 8 <= len(_digits(m.group(0))) <= 15:
            spans.append(m.span())
    for m in _GROUPED.finditer(text):
        spans.append(m.span())
    for m in _BR_MOBILE.finditer(text):
        spans.append(m.span())
    for m in _LEADING_ZERO.finditer(text):
        if 9 <= len(_digits(m.group(0))) <= 12:
            spans.append(m.span())
    for m in _LINK.finditer(text):
        spans.append(m.span(1))
    for m in _RUN.finditer(text):
        raw = m.group(0)
        digits = _digits(raw)
        if not 9 <= len(digits) <= 15 or len(set(digits)) == 1 or _DATE.search(raw):
            continue
        before = text[max(0, m.start() - 30):m.start()]
        if _CUE.search(before) and not _NOT_A_PHONE.search(before):
            spans.append(m.span())
    spans.sort()
    merged: list[tuple[int, int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def mask_text(text: str | None, email_token: str = "[EMAIL]", phone_token: str = "[PHONE]") -> tuple[str | None, int, int]:
    """Replace email addresses, then phone numbers. Returns (text, emails replaced, phones replaced)."""
    if not text:
        return text, 0, 0
    out, emails = EMAIL_RE.subn(email_token, text)
    phones = 0
    # Repeat: once a number is masked, its token counts as a cue for the next number in a list
    # ("call 0300..., 0301..., 0302..."), which a single pass would leave behind.
    for _ in range(20):
        spans = phone_spans(out)
        if not spans:
            break
        for start, end in reversed(spans):
            out = out[:start] + phone_token + out[end:]
        phones += len(spans)
    return out, emails, phones


def contact_details(text: str | None) -> list[str]:
    """What the patterns still find in a text ("email" or "phone" per hit). Empty for masked text."""
    if not text:
        return []
    return ["email"] * len(EMAIL_RE.findall(text)) + ["phone"] * len(phone_spans(text))


def self_test() -> None:
    masked = [
        "call (555) 123-4567 now", "reach me 555-123-4567", "Telephone: 555.123.4567", "text +1-555-123-4567.",
        "WhatsApp: +92 345 1234567", "at +923001234567.", "contact me on whatsapp : 9876543210", "Contact: 03001234567",
        "Contact: 0301 0805047", "pls contact Ravi 9876543210 VERY", "https://wa.me/923001234567", "Shop 012-3456789",
        "contacto en Colombia es: + 57 3001234567", "can message me : 9876543210", "Founder\np: 9041234567", "11 98765-4321 WhatsApp",
    ]
    kept = [
        "I give it 5555555555 stars", "le doy 1000000000% la recomiendo", "Order number: #123456789 thanks",
        "since 2026-03-30 17:58 no update", "tracking 12345678901234 with", "AWB number 123456789012. I have",
        "articles/123456789012", "ABN: 12 345 678 901", "CNPJ: 12.345.678/0001-90", "my conversation ID is 12345678901234, and my contact",
        "plan $19.99 USD #123456789 Mar 12",
    ]
    for text in masked:
        assert mask_text(text)[2] >= 1, f"should mask a phone number: {text!r}"
        assert contact_details(mask_text(text)[0]) == [], text
    for text in kept:
        assert mask_text(text)[0] == text, f"should be left alone: {text!r} -> {mask_text(text)[0]!r}"
    listed, _, n = mask_text("call 9876543210 - 9876543211 - 9876543212 - 9876543213 - 9876543214 today")
    assert n == 5 and not re.search(r"\d{5}", listed), listed
    emails = ["write to joe@example.com please", "store+12345678901@shopifyemail.com", "use name1234@gmail to get", "me (at) shop (dot) com"]
    for text in emails:
        out, n, _ = mask_text(text)
        assert n == 1 and "[EMAIL]" in out and contact_details(out) == [], (text, out)
    assert mask_text("A free Gmail account & Outlook sync")[0] == "A free Gmail account & Outlook sync"


if __name__ == "__main__":
    self_test()
    print("masking self-test passed")
