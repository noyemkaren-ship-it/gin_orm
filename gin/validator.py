from __future__ import annotations

import asyncio
import re
from typing import Any, Dict

EMAIL_REGEX = re.compile(
    r"^(?=.{6,254}$)[a-zA-Z0-9._%+-]{1,64}@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
)

DISPOSABLE_DOMAINS = {
    "10minutemail.com",
    "temp-mail.org",
    "guerrillamail.com",
    "mailinator.com",
    "yopmail.com",
    "throwawaymail.com",
}

WEAK_PATTERNS = ("qwerty", "12345", "password", "admin", "letmein", "welcome")

# Единое множество (было два разных определения — это был баг)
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
    "k": "к",
    "m": "м",
    "o": "о", "0": "о",
    "p": "р",
    "c": "с", "$": "с",
    "t": "т",
    "y": "у",
    "x": "х",
})


# ---------------------------------------------------------------------------
# Чистые sync-воркеры (запускаются в потоках через asyncio.to_thread)
# ---------------------------------------------------------------------------
def _check_email(email: str) -> bool:
    if not isinstance(email, str):
        return False
    email = email.strip().lower()
    if not EMAIL_REGEX.match(email):
        return False
    _, domain = email.split("@", 1)
    if ".." in email or domain in DISPOSABLE_DOMAINS:
        return False
    return True


def _check_password(password: str) -> bool:
    if not isinstance(password, str) or not (8 <= len(password) <= 128):
        return False
    if any(ch.isspace() for ch in password):
        return False

    has_upper = any(ch.isupper() for ch in password)
    has_lower = any(ch.islower() for ch in password)
    has_digit = any(ch.isdigit() for ch in password)
    has_special = any(not ch.isalnum() for ch in password)

    if not (has_upper and has_lower and has_digit and has_special):
        return False

    pwd_lower = password.lower()
    if any(pattern in pwd_lower for pattern in WEAK_PATTERNS):
        return False
    return True


def _check_profanity(text: str) -> bool:
    if not isinstance(text, str) or not text.strip():
        return False

    normalized = text.lower().translate(LEET_MAP)
    collapsed = re.sub(r"(.)\1+", r"\1", normalized)

    words = re.findall(r"[а-яa-z]+", collapsed)
    if any(word in BAD_WORDS for word in words):
        return True

    glued = re.sub(r"[^а-яa-z]", "", collapsed)
    if any(bad_word in glued for bad_word in BAD_WORDS if len(bad_word) >= 4):
        return True

    return False


# ---------------------------------------------------------------------------
# Sync-миксин — все методы объявлены явно, PyCharm видит их
# ---------------------------------------------------------------------------
class SyncValidatorMixin:
    def email_validate(self, email: str) -> bool:
        return _check_email(email)

    def password_validate(self, password: str) -> bool:
        return _check_password(password)

    def have_profanity_checker(self, text: str) -> bool:
        return _check_profanity(text)


# ---------------------------------------------------------------------------
# Async-миксин — все методы объявлены явно
# ---------------------------------------------------------------------------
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
        """Параллельно запускает все проверки, не блокируя event loop."""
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
    if not issubclass(cls, SyncValidatorMixin):
        cls = type(cls.__name__, (SyncValidatorMixin, cls), dict(cls.__dict__))
    return cls


def async_validate(cls: type) -> type:
    if not issubclass(cls, AsyncValidatorMixin):
        cls = type(cls.__name__, (AsyncValidatorMixin, cls), dict(cls.__dict__))
    return cls