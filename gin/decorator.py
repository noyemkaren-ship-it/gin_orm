from sqlalchemy import select
from gin.exceptions import (
    GinCannotCreate,
    GinInternalServerError,
    GinListIsEmpty,
    GinNotFound,
)


def sync_repository(cls):
    """Добавляет sync CRUD-методы. `self.session` — sessionmaker."""

    def create(self, model):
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

    def all(self, model, *, raise_if_empty: bool = False):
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

    def get(self, model, *, raise_if_missing: bool = True, **filters):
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

    def filter_to(self, model, *, raise_if_empty: bool = False, **filters):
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

    def delete(self, model):
        try:
            with self.session() as session:
                session.delete(model)
                session.commit()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to delete {type(model).__name__}: {e}"
            ) from e

    def update(self, model, **kwargs):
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

    methods = {
        "create": create,
        "all": all,
        "get": get,
        "filter": filter_to,
        "delete": delete,
        "update": update,
    }
    for name, fn in methods.items():
        if not hasattr(cls, name):
            setattr(cls, name, fn)
    return cls


def async_repository(cls):
    """Добавляет async CRUD-методы. `self.session` — async_sessionmaker."""

    async def create(self, model):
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

    async def all(self, model, *, raise_if_empty: bool = False):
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

    async def get(self, model, *, raise_if_missing: bool = True, **filters):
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

    async def filter_to(self, model, *, raise_if_empty: bool = False, **filters):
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

    async def delete(self, model):
        try:
            async with self.session() as session:
                await session.delete(model)
                await session.commit()
        except Exception as e:
            raise GinInternalServerError(
                f"failed to delete {type(model).__name__}: {e}"
            ) from e

    async def update(self, model, **kwargs):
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

    methods = {
        "create": create,
        "all": all,
        "get": get,
        "filter": filter_to,
        "delete": delete,
        "update": update,
    }
    for name, fn in methods.items():
        if not hasattr(cls, name):
            setattr(cls, name, fn)
    return cls