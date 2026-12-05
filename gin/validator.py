import re

BAD_WORDS = {
    'блять', 'сука', 'пенис', 'гандон', 'хуеглот', 'fuck',
    'хуй', 'хyй', 'блядина', 'нахуй', 'ебал', 'ебут',
    'ебать', 'ебанько', 'гитлер', 'нацисты', 'фюрер',
}

def sync_validate(cls):
    def email_validate(self, email: str) -> bool:
        if email.count('@') != 1:
            return False
        local, domain = email.split('@')
        if '.' not in domain:
            return False
        return len(local) >= 2 and len(domain) >= 4

    def password_validate(self, password: str) -> bool:
        if len(password) < 6:
            return False
        pwd_lower = password.lower()
        return not pwd_lower.startswith(('qwerty', '12345'))

    def have_profanity_checker(self, text: str) -> bool:
        words = re.findall(r'\w+', text.lower())
        return any(word in BAD_WORDS for word in words)

    methods = {
        'email_validate': email_validate,
        'password_validate': password_validate,
        'have_profanity_checker': have_profanity_checker,
    }
    for name, fn in methods.items():
        if not hasattr(cls, name):
            setattr(cls, name, fn)
    return cls


import asyncio
from typing import Dict, Any

# Базовые регулярные выражения (компилируются один раз при загрузке модуля)
EMAIL_REGEX = re.compile(
    r"^(?=.{6,254}$)[a-zA-Z0-9._%+-]{1,64}@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
)
DISPOSABLE_DOMAINS = {
    "10minutemail.com", "temp-mail.org", "guerrillamail.com",
    "mailinator.com", "yopmail.com", "throwawaymail.com"
}

WEAK_PATTERNS = ("qwerty", "12345", "password", "admin", "letmein", "welcome")

BAD_WORDS = {
    "блять", "сука", "пенис", "гандон", "хуеглот", "fuck",
    "хуй", "блядина", "нахуй", "ебал", "ебут", "ебать",
    "ебанько", "гитлер", "нацисты", "фюрер", "пидор", "пизда"
}

# Таблица замены символов-обманок (латиница/цифры -> кириллица)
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


# --- Синхронные тяжёлые воркеры (будут запускаться в отдельных потоках) ---

def _sync_check_email(email: str) -> bool:
    if not isinstance(email, str):
        return False
    email = email.strip().lower()
    if not EMAIL_REGEX.match(email):
        return False
    _, domain = email.split("@", 1)
    if ".." in email or domain in DISPOSABLE_DOMAINS:
        return False
    return True


def _sync_check_password(password: str) -> bool:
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


def _sync_check_profanity(text: str) -> bool:
    if not isinstance(text, str) or not text.strip():
        return False

    # 1. Приводим к нижнему регистру и заменяем обманки (хyй, сyка, 6лять)
    normalized = text.lower().translate(LEET_MAP)

    # 2. Убираем повторяющиеся подряд буквы (сууука -> сука)
    collapsed = re.sub(r"(.)\1+", r"\1", normalized)

    # 3. Проверяем обычные слова
    words = re.findall(r"[а-яa-z]+", collapsed)
    if any(word in BAD_WORDS for word in words):
        return True

    # 4. Проверяем склеенный текст на случай обхода пробелами/точками ("с.у.к.а")
    glued = re.sub(r"[^а-яa-z]", "", collapsed)
    if any(bad_word in glued for bad_word in BAD_WORDS if len(bad_word) >= 4):
        return True

    return False


# --- Асинхронный декоратор класса ---

def async_validate(cls):
    async def email_validate(self, email: str) -> bool:
        return await asyncio.to_thread(_sync_check_email, email)

    async def password_validate(self, password: str) -> bool:
        return await asyncio.to_thread(_sync_check_password, password)

    async def have_profanity_checker(self, text: str) -> bool:
        return await asyncio.to_thread(_sync_check_profanity, text)

    async def validate_user_payload(
        self, email: str, password: str, bio_text: str = ""
    ) -> Dict[str, Any]:
        """Запускает все проверки параллельно в отдельных потоках без блокировки loop."""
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

    methods = {
        "email_validate": email_validate,
        "password_validate": password_validate,
        "have_profanity_checker": have_profanity_checker,
        "validate_user_payload": validate_user_payload,
    }
    for name, fn in methods.items():
        if not hasattr(cls, name):
            setattr(cls, name, fn)
    return cls
