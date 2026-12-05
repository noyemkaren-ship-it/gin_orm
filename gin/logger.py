import asyncio
import logging
from datetime import datetime
from pathlib import Path
from enum import Enum


class LogLevel(Enum):
    ECHO = "ECHO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class AsyncLogger:
    """
    Асинхронный логгер с записью в консоль и в файл.

    Особенности:
    - Никаких asyncio.run() внутри корутин (это антипаттерн!)
    - Запись в файл через asyncio.to_thread (не блокирует event loop)
    - asyncio.Lock для сериализации записи в файл
    - Буферизация + периодический flush
    - Корректное закрытие через async context manager
    """

    def __init__(
            self,
            host: str,
            port: int,
            file_path: str | Path | None = None,
            buffer_size: int = 10,
            flush_interval: float = 2.0,
    ) -> None:
        self.host = host
        self.port = port
        self.file_path = Path(file_path) if file_path else None
        self.buffer_size = buffer_size
        self.flush_interval = flush_interval

        self._buffer: list[str] = []
        self._lock = asyncio.Lock()
        self._closed = False
        self._flush_task: asyncio.Task | None = None
        self._started = False

    # ---------- lifecycle ----------
    async def __aenter__(self) -> "AsyncLogger":
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.close()

    async def start(self) -> None:
        if self._started:
            return
        self._started = True
        if self.file_path:
            self.file_path.parent.mkdir(parents=True, exist_ok=True)
            # создаём/очищаем файл при старте
            await asyncio.to_thread(self.file_path.write_text, "", encoding="utf-8")
            self._flush_task = asyncio.create_task(self._periodic_flush())

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._flush_task:
            self._flush_task.cancel()
            try:
                await self._flush_task
            except asyncio.CancelledError:
                pass
        await self._flush()

    # ---------- formatting ----------
    def _format(self, level: LogLevel, msg: str) -> str:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        return f"[{ts}] [{level.value}] {self.host}:{self.port}: {msg}"

    # ---------- public API ----------
    async def echo(self, msg: str) -> None:
        await self._log(LogLevel.ECHO, msg)

    async def warning(self, msg: str) -> None:
        await self._log(LogLevel.WARNING, msg)

    async def error(self, msg: str) -> None:
        await self._log(LogLevel.ERROR, msg)

    # ---------- internals ----------
    async def _log(self, level: LogLevel, msg: str) -> None:
        if self._closed:
            raise RuntimeError("Logger is closed")
        if not self._started:
            await self.start()

        line = self._format(level, msg)
        print(line)  # не блокирующая запись в консоль

        if self.file_path:
            async with self._lock:
                self._buffer.append(line)
                if len(self._buffer) >= self.buffer_size:
                    await self._flush_locked()

    async def _flush_locked(self) -> None:
        """Вызывается под удержанным self._lock."""
        if not self._buffer or not self.file_path:
            return
        chunk = "\n".join(self._buffer) + "\n"
        self._buffer.clear()
        try:
            await asyncio.to_thread(self._append_to_file, chunk)
        except Exception as e:
            print(f"[LOGGER] file write failed: {e}")

    async def _flush(self) -> None:
        async with self._lock:
            await self._flush_locked()

    def _append_to_file(self, text: str) -> None:
        with self.file_path.open("a", encoding="utf-8") as f:
            f.write(text)

    async def _periodic_flush(self) -> None:
        try:
            while True:
                await asyncio.sleep(self.flush_interval)
                await self._flush()
        except asyncio.CancelledError:
            raise