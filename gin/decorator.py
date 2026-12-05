from __future__ import annotations

from typing import Any, Generic, Sequence, TypeVar

from sqlalchemy import select

from gin.exceptions import (
    GinCannotCreate,
    GinInternalServerError,
    GinListIsEmpty,
    GinNotFound,
)

ModelT = TypeVar("ModelT")


# ---------------------------------------------------------------------------
# Синхронный миксин — методы объявлены явно, PyCharm их видит
# ---------------------------------------------------------------------------
class SyncRepositoryMixin(Generic[ModelT]):
    """Миксин sync CRUD. Ожидает у наследника атрибут `session` — sessionmaker."""

    # Объявляем, чтобы PyCharm знал о существовании атрибута.
    # Реальное значение задаёт наследник.
    session: Any

    def create(self, model: ModelT) -> ModelT:
        try:
            with self.session() as session:
                session.add(model)
                session.commit()
                session.refresh(model)
                return model
        except GinCannotCreate:
            raise
        except Exception as e:
            raise GinCannotCreate(
                f"cannot create {type(model).__name__}: {e}"
            ) from e

    def all(
        self, model: type[ModelT], *, raise_if_empty: bool = False
    ) -> Sequence[ModelT]:
        try:
            with self.session() as session:
                result = session.execute(select(model))
                items = result.scalars().all()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to fetch {model.__name__}: {e}"
            ) from e

        if raise_if_empty and not items:
            raise GinListIsEmpty(f"{model.__name__} list is empty")
        return items

    def get(
        self,
        model: type[ModelT],
        *,
        raise_if_missing: bool = True,
        **filters: Any,
    ) -> ModelT | None:
        try:
            with self.session() as session:
                stmt = select(model).filter_by(**filters)
                obj = session.execute(stmt).scalar_one_or_none()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to get {model.__name__}: {e}"
            ) from e

        if obj is None and raise_if_missing:
            raise GinNotFound(model.__name__, **filters)
        return obj

    def filter(
        self,
        model: type[ModelT],
        *,
        raise_if_empty: bool = False,
        **filters: Any,
    ) -> Sequence[ModelT]:
        try:
            with self.session() as session:
                stmt = select(model).filter_by(**filters)
                items = session.execute(stmt).scalars().all()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to filter {model.__name__}: {e}"
            ) from e

        if raise_if_empty and not items:
            raise GinListIsEmpty(
                f"{model.__name__} filter result is empty ({filters})"
            )
        return items

    # Обратная совместимость со старым именем `filter_to`
    filter_to = filter

    def delete(self, model: ModelT) -> None:
        try:
            with self.session() as session:
                session.delete(model)
                session.commit()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to delete {type(model).__name__}: {e}"
            ) from e

    def update(self, model: ModelT, **kwargs: Any) -> ModelT:
        try:
            with self.session() as session:
                for key, value in kwargs.items():
                    setattr(model, key, value)
                session.add(model)
                session.commit()
                session.refresh(model)
                return model
        except Exception as e:
            raise GinInternalServerError(
                f"failed to update {type(model).__name__}: {e}"
            ) from e


# ---------------------------------------------------------------------------
# Асинхронный миксин
# ---------------------------------------------------------------------------
class AsyncRepositoryMixin(Generic[ModelT]):
    """Миксин async CRUD. Ожидает у наследника `session` — async_sessionmaker."""

    session: Any

    async def create(self, model: ModelT) -> ModelT:
        try:
            async with self.session() as session:
                session.add(model)
                await session.commit()
                await session.refresh(model)
                return model
        except GinCannotCreate:
            raise
        except Exception as e:
            raise GinCannotCreate(
                f"cannot create {type(model).__name__}: {e}"
            ) from e

    async def all(
        self, model: type[ModelT], *, raise_if_empty: bool = False
    ) -> Sequence[ModelT]:
        try:
            async with self.session() as session:
                result = await session.execute(select(model))
                items = result.scalars().all()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to fetch {model.__name__}: {e}"
            ) from e

        if raise_if_empty and not items:
            raise GinListIsEmpty(f"{model.__name__} list is empty")
        return items

    async def get(
        self,
        model: type[ModelT],
        *,
        raise_if_missing: bool = True,
        **filters: Any,
    ) -> ModelT | None:
        try:
            async with self.session() as session:
                stmt = select(model).filter_by(**filters)
                obj = (await session.execute(stmt)).scalar_one_or_none()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to get {model.__name__}: {e}"
            ) from e

        if obj is None and raise_if_missing:
            raise GinNotFound(model.__name__, **filters)
        return obj

    async def filter(
        self,
        model: type[ModelT],
        *,
        raise_if_empty: bool = False,
        **filters: Any,
    ) -> Sequence[ModelT]:
        try:
            async with self.session() as session:
                stmt = select(model).filter_by(**filters)
                items = (await session.execute(stmt)).scalars().all()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to filter {model.__name__}: {e}"
            ) from e

        if raise_if_empty and not items:
            raise GinListIsEmpty(
                f"{model.__name__} filter result is empty ({filters})"
            )
        return items

    filter_to = filter

    async def delete(self, model: ModelT) -> None:
        try:
            async with self.session() as session:
                await session.delete(model)
                await session.commit()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to delete {type(model).__name__}: {e}"
            ) from e

    async def update(self, model: ModelT, **kwargs: Any) -> ModelT:
        try:
            async with self.session() as session:
                for key, value in kwargs.items():
                    setattr(model, key, value)
                session.add(model)
                await session.commit()
                await session.refresh(model)
                return model
        except Exception as e:
            raise GinInternalServerError(
                f"failed to update {type(model).__name__}: {e}"
            ) from e


# ---------------------------------------------------------------------------
# Декораторы — оставлены для обратной совместимости.
# Внутри они просто подмешивают миксины, поэтому PyCharm их тоже видит
# (методы уже описаны в миксинах).
# ---------------------------------------------------------------------------
def sync_repository(cls: type) -> type:
    """Добавляет sync CRUD-методы (совместимый фасад над SyncRepositoryMixin)."""
    if not issubclass(cls, SyncRepositoryMixin):
        cls = type(cls.__name__, (SyncRepositoryMixin, cls), dict(cls.__dict__))
    return cls


def async_repository(cls: type) -> type:
    """Добавляет async CRUD-методы (совместимый фасад над AsyncRepositoryMixin)."""
    if not issubclass(cls, AsyncRepositoryMixin):
        cls = type(cls.__name__, (AsyncRepositoryMixin, cls), dict(cls.__dict__))
    return cls