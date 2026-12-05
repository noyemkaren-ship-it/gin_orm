from __future__ import annotations

import asyncio
import re
from typing import Any, Dict

EMAIL_REGEX = re.compile(
    r"^(?=.{6,254}$)[a-zA-Z0-9._%+-]{1,64}@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
)

DISPOSABLE_DOMAINS = {
    "10minutemail.com", "temp-mail.org", "guerrillamail.com",
    "mailinator.com", "yopmail.com", "throwawaymail.com",
}

WEAK_PATTERNS = ("qwerty", "12345", "password", "admin", "letmein", "welcome")

BAD_WORDS = {
    "блять", "сука", "пенис", "гандон", "хуеглот", "fuck",
    "хуй", "хyй", "блядина", "нахуй", "ебал", "ебут",
    "ебать", "ебанько", "гитлер", "нацисты", "фюрер",
    "пидор", "пизда",
}

LEET_MAP = str.maketrans({
    "a": "а", "@": "а", "4": "а",
    "b": "б", "6": "б",
    "e": "е", "3": "е", "ё": "е",
    "k": "к", "m": "м",
    "o": "о", "0": "о",
    "p": "р", "c": "с", "$": "с",
    "t": "т", "y": "у", "x": "х",
})


def _check_email(email: str) -> bool:
    if not isinstance(email, str):
        return False
    email = email.strip().lower()
    if not EMAIL_REGEX.match(email):
        return False
    _, domain = email.split("@", 1)
    return ".." not in email and domain not in DISPOSABLE_DOMAINS


def _check_password(password: str) -> bool:
    if not isinstance(password, str) or not (8 <= len(password) <= 128):
        return False
    if any(ch.isspace() for ch in password):
        return False
    if not (any(c.isupper() for c in password)
            and any(c.islower() for c in password)
            and any(c.isdigit() for c in password)
            and any(not c.isalnum() for c in password)):
        return False
    pwd = password.lower()
    return not any(p in pwd for p in WEAK_PATTERNS)


def _check_profanity(text: str) -> bool:
    if not isinstance(text, str) or not text.strip():
        return False
    collapsed = re.sub(r"(.)\1+", r"\1", text.lower().translate(LEET_MAP))
    words = re.findall(r"[а-яa-z]+", collapsed)
    if any(w in BAD_WORDS for w in words):
        return True
    glued = re.sub(r"[^а-яa-z]", "", collapsed)
    return any(w in glued for w in BAD_WORDS if len(w) >= 4)


class SyncValidatorMixin:
    def email_validate(self, email: str) -> bool:
        return _check_email(email)

    def password_validate(self, password: str) -> bool:
        return _check_password(password)

    def have_profanity_checker(self, text: str) -> bool:
        return _check_profanity(text)


class AsyncValidatorMixin:
    async def email_validate(self, email: str) -> bool:
        return await asyncio.to_thread(_check_email, email)

    async def password_validate(self, password: str) -> bool:
        return await asyncio.to_thread(_check_password, password)

    async def have_profanity_checker(self, text: str) -> bool:
        return await asyncio.to_thread(_check_profanity, text)

    async def validate_user_payload(
        self, email: str, password: str, bio_text: str = ""
    ) -> Dict[str, Any]:
        email_ok, password_ok, has_profanity = await asyncio.gather(
            self.email_validate(email),
            self.password_validate(password),
            self.have_profanity_checker(bio_text),
        )
        return {
            "is_valid": email_ok and password_ok and not has_profanity,
            "email_valid": email_ok,
            "password_valid": password_ok,
            "clean_text": not has_profanity,
        }


def sync_validate(cls: type) -> type:
    return cls


def async_validate(cls: type) -> type:
    return cls