from __future__ import annotations

from typing import Any, AsyncContextManager, Callable, ContextManager, Generic, Protocol, Sequence, TypeVar

from sqlalchemy import func, select
from sqlalchemy.exc import MultipleResultsFound, NoResultFound

from gin_orm.exceptions import (
    GinCannotCreate,
    GinInternalServerError,
    GinListIsEmpty,
    GinNotFound,
)

ModelT = TypeVar("ModelT")

__all__ = [
    "SyncRepositoryMixin",
    "AsyncRepositoryMixin",
    "sync_repository",
    "async_repository",
]


# ---------- Протоколы сессий ----------

class SyncSessionFactory(Protocol):
    def __call__(self) -> ContextManager[Any]: ...


class AsyncSessionFactory(Protocol):
    def __call__(self) -> AsyncContextManager[Any]: ...


# ---------- Sync ----------

class SyncRepositoryMixin(Generic[ModelT]):
    session: SyncSessionFactory

    # ----- helpers -----

    @staticmethod
    def _model_name(model: Any) -> str:
        return getattr(model, "__name__", repr(model))

    def _handle_get_error(self, model: type[ModelT], filters: dict, exc: Exception) -> None:
        """Централизованная обработка ошибок get/first."""
        if isinstance(exc, MultipleResultsFound):
            raise GinInternalServerError(
                f"multiple {self._model_name(model)} rows match filters {filters}; "
                f"use filter() to get all"
            ) from exc
        if isinstance(exc, NoResultFound):
            return  # не ошибка — вернёт None выше
        raise GinInternalServerError(
            f"failed to get {self._model_name(model)}: {exc}"
        ) from exc

    # ----- CRUD -----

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
                f"cannot create {self._model_name(type(model))}: {e}"
            ) from e

    def all(self, model: type[ModelT], *, raise_if_empty: bool = False) -> Sequence[ModelT]:
        try:
            with self.session() as session:
                items = session.execute(select(model)).scalars().all()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to fetch {self._model_name(model)}: {e}"
            ) from e
        if raise_if_empty and not items:
            raise GinListIsEmpty(f"{self._model_name(model)} list is empty")
        return items

    def get(
        self, model: type[ModelT], *, raise_if_missing: bool = True, **filters: Any
    ) -> ModelT | None:
        try:
            with self.session() as session:
                obj = session.execute(
                    select(model).filter_by(**filters)
                ).scalar_one_or_none()
        except MultipleResultsFound as e:
            self._handle_get_error(model, filters, e)
            return None  # недостижимо, для mypy
        except NoResultFound:
            obj = None
        except Exception as e:
            self._handle_get_error(model, filters, e)
            return None
        if obj is None and raise_if_missing:
            raise GinNotFound(self._model_name(model), **filters)
        return obj

    def first(
        self, model: type[ModelT], *, raise_if_missing: bool = False, **filters: Any
    ) -> ModelT | None:
        """Первая запись по фильтру. Не падает на дублях — в отличие от get()."""
        try:
            with self.session() as session:
                obj = session.execute(
                    select(model).filter_by(**filters)
                ).scalars().first()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to get first {self._model_name(model)}: {e}"
            ) from e
        if obj is None and raise_if_missing:
            raise GinNotFound(self._model_name(model), **filters)
        return obj

    def filter(
        self, model: type[ModelT], *, raise_if_empty: bool = False, **filters: Any
    ) -> Sequence[ModelT]:
        try:
            with self.session() as session:
                items = session.execute(
                    select(model).filter_by(**filters)
                ).scalars().all()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to filter {self._model_name(model)}: {e}"
            ) from e
        if raise_if_empty and not items:
            raise GinListIsEmpty(
                f"{self._model_name(model)} filter result is empty ({filters})"
            )
        return items

    filter_to = filter

    def count(self, model: type[ModelT], **filters: Any) -> int:
        try:
            with self.session() as session:
                stmt = select(func.count()).select_from(model).filter_by(**filters)
                return int(session.execute(stmt).scalar_one())
        except Exception as e:
            raise GinInternalServerError(
                f"failed to count {self._model_name(model)}: {e}"
            ) from e

    def exists(self, model: type[ModelT], **filters: Any) -> bool:
        return self.count(model, **filters) > 0

    def delete(self, model: ModelT) -> None:
        try:
            with self.session() as session:
                session.delete(model)
                session.commit()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to delete {self._model_name(type(model))}: {e}"
            ) from e

    def update(self, model: ModelT, **kwargs: Any) -> ModelT:
        try:
            with self.session() as session:
                merged = session.merge(model)  # безопасно для detached
                for key, value in kwargs.items():
                    setattr(merged, key, value)
                session.commit()
                session.refresh(merged)
                return merged
        except Exception as e:
            raise GinInternalServerError(
                f"failed to update {self._model_name(type(model))}: {e}"
            ) from e


# ---------- Async ----------

class AsyncRepositoryMixin(Generic[ModelT]):
    session: AsyncSessionFactory

    @staticmethod
    def _model_name(model: Any) -> str:
        return getattr(model, "__name__", repr(model))

    def _handle_get_error(self, model: type[ModelT], filters: dict, exc: Exception) -> None:
        if isinstance(exc, MultipleResultsFound):
            raise GinInternalServerError(
                f"multiple {self._model_name(model)} rows match filters {filters}; "
                f"use filter() to get all"
            ) from exc
        if isinstance(exc, NoResultFound):
            return
        raise GinInternalServerError(
            f"failed to get {self._model_name(model)}: {exc}"
        ) from exc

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
                f"cannot create {self._model_name(type(model))}: {e}"
            ) from e

    async def all(self, model: type[ModelT], *, raise_if_empty: bool = False) -> Sequence[ModelT]:
        try:
            async with self.session() as session:
                items = (await session.execute(select(model))).scalars().all()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to fetch {self._model_name(model)}: {e}"
            ) from e
        if raise_if_empty and not items:
            raise GinListIsEmpty(f"{self._model_name(model)} list is empty")
        return items

    async def get(
        self, model: type[ModelT], *, raise_if_missing: bool = True, **filters: Any
    ) -> ModelT | None:
        try:
            async with self.session() as session:
                obj = (await session.execute(
                    select(model).filter_by(**filters)
                )).scalar_one_or_none()
        except MultipleResultsFound as e:
            self._handle_get_error(model, filters, e)
            return None
        except NoResultFound:
            obj = None
        except Exception as e:
            self._handle_get_error(model, filters, e)
            return None
        if obj is None and raise_if_missing:
            raise GinNotFound(self._model_name(model), **filters)
        return obj

    async def first(
        self, model: type[ModelT], *, raise_if_missing: bool = False, **filters: Any
    ) -> ModelT | None:
        try:
            async with self.session() as session:
                obj = (await session.execute(
                    select(model).filter_by(**filters)
                )).scalars().first()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to get first {self._model_name(model)}: {e}"
            ) from e
        if obj is None and raise_if_missing:
            raise GinNotFound(self._model_name(model), **filters)
        return obj

    async def filter(
        self, model: type[ModelT], *, raise_if_empty: bool = False, **filters: Any
    ) -> Sequence[ModelT]:
        try:
            async with self.session() as session:
                items = (await session.execute(
                    select(model).filter_by(**filters)
                )).scalars().all()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to filter {self._model_name(model)}: {e}"
            ) from e
        if raise_if_empty and not items:
            raise GinListIsEmpty(
                f"{self._model_name(model)} filter result is empty ({filters})"
            )
        return items

    filter_to = filter

    async def count(self, model: type[ModelT], **filters: Any) -> int:
        try:
            async with self.session() as session:
                stmt = select(func.count()).select_from(model).filter_by(**filters)
                return int((await session.execute(stmt)).scalar_one())
        except Exception as e:
            raise GinInternalServerError(
                f"failed to count {self._model_name(model)}: {e}"
            ) from e

    async def exists(self, model: type[ModelT], **filters: Any) -> bool:
        return await self.count(model, **filters) > 0

    async def delete(self, model: ModelT) -> None:
        try:
            async with self.session() as session:
                session.delete(model)  # ✅ синхронный в SQLAlchemy 2.0
                await session.commit()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to delete {self._model_name(type(model))}: {e}"
            ) from e

    async def update(self, model: ModelT, **kwargs: Any) -> ModelT:
        try:
            async with self.session() as session:
                merged = await session.merge(model)  # ✅ безопасно для detached
                for key, value in kwargs.items():
                    setattr(merged, key, value)
                await session.commit()
                await session.refresh(merged)
                return merged
        except Exception as e:
            raise GinInternalServerError(
                f"failed to update {self._model_name(type(model))}: {e}"
            ) from e


# ---------- Декораторы ----------

def sync_repository(cls: type) -> type:
    if not issubclass(cls, SyncRepositoryMixin):
        raise TypeError(
            f"{cls.__name__} must inherit from SyncRepositoryMixin"
        )
    return cls


def async_repository(cls: type) -> type:
    if not issubclass(cls, AsyncRepositoryMixin):
        raise TypeError(
            f"{cls.__name__} must inherit from AsyncRepositoryMixin"
        )
    return cls