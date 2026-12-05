"""Исключения gin_orm — для аккуратной обработки ошибок репозитория."""


class GinError(Exception):
    """Базовое исключение библиотеки gin_orm."""


class GinNotFound(GinError):
    """Запись не найдена (get / update / delete по несуществующему объекту)."""

    def __init__(self, model: str = "Record", **filters):
        self.model = model
        self.filters = filters
        detail = ", ".join(f"{k}={v!r}" for k, v in filters.items()) or "no filters"
        super().__init__(f"{model} not found ({detail})")


class GinCannotCreate(GinError):
    """Не удалось создать запись (unique, NULL, FK и т.п.)."""

    def __init__(self, reason: str = "cannot create record"):
        self.reason = reason
        super().__init__(reason)


class GinListIsEmpty(GinError):
    """Список пуст, хотя ожидался хотя бы один элемент."""

    def __init__(self, reason: str = "list is empty"):
        self.reason = reason
        super().__init__(reason)


class GinInternalServerError(GinError):
    """Внутренняя ошибка БД / сессии / транзакции."""

    def __init__(self, reason: str = "internal database error"):
        self.reason = reason
        super().__init__(reason)