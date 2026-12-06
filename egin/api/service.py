from typing import Callable, Any
from fastapi import FastAPI
from fastapi.responses import FileResponse
import mimetypes


def route(path: str, methods: list[str], tags: list[str] | None = None, **kwargs: Any):
    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        if not hasattr(func, "_routes"):
            func._routes = []
        func._routes.append({
            "path": path,
            "methods": methods,
            "tags": tags,
            "kwargs": kwargs,
        })
        return func
    return decorator

def get(path: str, tags: list[str] | None = None, **kwargs: Any):
    return route(path, ["GET"], tags=tags, **kwargs)

def post(path: str, tags: list[str] | None = None, **kwargs: Any):
    return route(path, ["POST"], tags=tags, **kwargs)

def update(path: str, tags: list[str] | None = None, partial: bool = False, **kwargs: Any):
    method = "PATCH" if partial else "PUT"
    return route(path, [method], tags=tags, **kwargs)

def delete(path: str, tags: list[str] | None = None, **kwargs: Any):
    return route(path, ["DELETE"], tags=tags, **kwargs)


class GinService:
    def __init__(self, app: FastAPI):
        self.app = app

    def send_file(self, filepath: str, filename: str) -> FileResponse:
        mime_type, _ = mimetypes.guess_type(filename)
        return FileResponse(path=filepath, filename=filename, media_type=mime_type)

    def initial_app(self) -> None:
        """Автоматически находит все декорированные методы и регистрирует их в FastAPI."""
        for attr_name in dir(self):
            # Пропускаем магические методы, чтобы не сломать FastAPI
            if attr_name.startswith("__"):
                continue
            attr = getattr(self, attr_name)
            if callable(attr) and hasattr(attr, "_routes"):
                for route_info in attr._routes:
                    self.app.add_api_route(
                        path=route_info["path"],
                        endpoint=attr,
                        methods=route_info["methods"],
                        tags=route_info["tags"],
                        **route_info["kwargs"],
                    )