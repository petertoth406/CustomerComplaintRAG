"""Minimal redaction of boundary greetings/signatures and contact/ID patterns.

Names in narrative text, addresses and source URLs still require manual review.
"""

import re
from dataclasses import replace

from app.models.document import CanonicalDocument, join_message_text


EMAIL = re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]+@[\w-]+(?:\.[\w-]+)+")
GREETING = re.compile(
    r"^\s*(?:tisztelt|kedves)\b"
    r"(?:\b(?:dr|prof|ifj|id)\.|(?-i:[A-ZÁÉÍÓÖŐÚÜŰ])\.|[^!,:.\n]){0,120}"
    r"(?:[!,:.]+|\n)\s*", re.IGNORECASE,
)
CLOSING_WORDS = r"tisztelettel|köszönettel|üdvözlettel|üdvözettel|udvozlettel|üdv|udv"
CLOSING = re.compile(
    rf"\b(?:(?:hálás|szívélyes)\s+)?(?:{CLOSING_WORDS})\b"
    rf"(?:[ \t,]+(?:és[ \t]+)?(?:hálás[ \t]+)?(?:{CLOSING_WORDS})\b)*"
    r"(?=\s*(?:[:,.!\n]|$|(?-i:[A-ZÁÉÍÓÖŐÚÜŰ])))"
    r"(?=[\s\S]{0,200}$)", re.IGNORECASE,
)
PHONE = re.compile(
    r"(?<!\w)(?:\+[ \t]*\d{1,3}|0036|06)[ \t()./-]*\d(?:[ \t()./-]*\d){7,11}(?!\d)"
)
LABELED_PHONE = re.compile(
    r"\b(?:telefon(?:szám(?:om|a|unk)?)?|tel\.?|fax|mobil|phone|viber)"
    r"[ \t.:]*(?P<number>(?:\+|00)?\d(?:[ \t()./-]*\d){3,13})(?!\d)", re.IGNORECASE,
)
ID_EXPRESSION = re.compile(r"(?<!\w)[A-Za-z0-9]+(?:[./-][A-Za-z0-9]+)*(?!\w)")
DATE = re.compile(r"(?:\d{4}[./-]\d{1,2}[./-]\d{1,2}|\d{1,2}[./-]\d{1,2}[./-]\d{4})")
MONEY_SUFFIX = re.compile(r"^[ \t]*(?:Ft\b|HUF\b|EUR\b|USD\b|forint\w*|euró\w*|€|\$)", re.IGNORECASE)


def mask_contacts(text: str) -> str:
    text = EMAIL.sub("[EMAIL]", text)
    text = PHONE.sub(lambda match: match.group() if DATE.match(match.group()) else "[TELEFON]", text)
    return LABELED_PHONE.sub(lambda match: match.group().replace(match.group("number"), "[TELEFON]"), text)


def _signature_tail(text: str) -> bool:
    # Accept names/initials and common job titles, not follow-up sentences.
    text = re.sub(r"\([^)]*\)", "", text)
    text = text.replace("[EMAIL]", "").replace("[TELEFON]", "").replace("[AZONOSÍTÓ]", "")
    words = []
    for line in text.splitlines():
        line = re.split(r"\b(?:ügyfélszolgálat\w*|ügyvezető|munkatárs|szervizvezető|vevőszolgálat)\b", line,
                        maxsplit=1, flags=re.IGNORECASE)[0]
        words.extend(re.findall(r"[^\W\d_]+", line))
    return len(words) <= 6 and all(word[0].isupper() for word in words)


def anonymize_text(text: str) -> str:
    text = mask_contacts(text.strip())

    def mask_identifier(match: re.Match) -> str:
        value = match.group()
        if sum(char.isdigit() for char in value) < 5 or DATE.fullmatch(value):
            return value
        if re.fullmatch(r"\d+(?:[.,]\d+)*(?:Ft|HUF|EUR|USD|forint\w*|euró\w*)", value, re.IGNORECASE):
            return value
        if re.fullmatch(r"\d+(?:[.,]\d+)*", value) and MONEY_SUFFIX.match(text[match.end():]):
            return value
        return "[AZONOSÍTÓ]"

    text = ID_EXPRESSION.sub(mask_identifier, text)
    while greeting := GREETING.match(text):
        text = text[greeting.end():].lstrip()
    while True:
        closing = next((match for match in reversed(list(CLOSING.finditer(text)))
                        if _signature_tail(text[match.end():])), None)
        if closing is None:
            break
        text = text[:closing.start()].rstrip(" ,;:–-\n")
    return text.strip()


def anonymize_documents(documents: list[CanonicalDocument]) -> list[CanonicalDocument]:
    result = []
    for document in documents:
        messages = []
        removed_answer_urls = set()
        for message in document.messages:
            text = (mask_contacts(message.text) if message.type == "answer_reference"
                    else anonymize_text(message.text))
            if text:
                messages.append(replace(message, text=text))
            elif message.type == "answer":
                removed_answer_urls.add(message.url)
        if not any(message.type == "complaint" for message in messages):
            continue
        surviving_answer_urls = {message.url for message in messages if message.type == "answer"}
        messages = [
            replace(message, resolution_status="unresolved", resolution_error="answer_removed_by_anonymization")
            if (message.type == "answer_reference" and message.resolution_status == "resolved"
                and message.url in removed_answer_urls - surviving_answer_urls)
            else message for message in messages
        ]
        result.append(replace(document, messages=messages, text=join_message_text(messages)))
    return result
