"""
Async-capable template engine (Jinja-like subset).

Features:
  * {{ expr }}       — variable output, autoescaped by default
  * {{ expr | f }}   — filters (upper, lower, title, trim, length, int, float,
                        str, safe, default("x"), join(", "))
  * {% if cond %} … {% else %} … {% endif %}
  * {% for x in seq %} … {% endfor %}  with `loop` variable
  * {% include "name" %}
  * async: AsyncTemplateEngine.arender(), engine.arender_string()
"""
from __future__ import annotations

import asyncio
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any, Callable


class TemplateError(Exception):
    pass


# --------------------------------------------------------------------------- #
# AST
# --------------------------------------------------------------------------- #
class _Node:
    __slots__ = ()

    def render(self, engine: "TemplateEngine", ctx: dict) -> str:
        raise NotImplementedError

    async def arender(self, engine: "AsyncTemplateEngine", ctx: dict) -> str:
        raise NotImplementedError


class _Text(_Node):
    __slots__ = ("s",)

    def __init__(self, s: str) -> None:
        self.s = s

    def render(self, engine, ctx):
        return self.s

    async def arender(self, engine, ctx):
        return self.s


class _Var(_Node):
    __slots__ = ("expr",)

    def __init__(self, expr: str) -> None:
        self.expr = expr

    def render(self, engine, ctx):
        return engine._render_var(self.expr, ctx)

    async def arender(self, engine, ctx):
        return engine._render_var(self.expr, ctx)


class _If(_Node):
    __slots__ = ("cond", "body", "else_body")

    def __init__(self, cond: str) -> None:
        self.cond = cond
        self.body: list[_Node] = []
        self.else_body: list[_Node] = []

    def render(self, engine, ctx):
        branch = self.body if engine._eval(self.cond, ctx) else self.else_body
        return engine._render_ast(branch, ctx)

    async def arender(self, engine, ctx):
        branch = self.body if engine._eval(self.cond, ctx) else self.else_body
        return await engine._arender_ast(branch, ctx)


class _For(_Node):
    __slots__ = ("var", "iter_expr", "body")

    def __init__(self, var: str, iter_expr: str) -> None:
        self.var = var
        self.iter_expr = iter_expr
        self.body: list[_Node] = []

    def _iter(self, engine, ctx):
        items = engine._eval(self.iter_expr, ctx)
        if items is None:
            return []
        if isinstance(items, dict):
            return list(items)
        try:
            return list(items)
        except TypeError:
            return []

    def render(self, engine, ctx):
        items = self._iter(engine, ctx)
        n = len(items)
        out = []
        for i, item in enumerate(items):
            local = dict(ctx)
            local[self.var] = item
            local["loop"] = {
                "index": i + 1, "index0": i,
                "first": i == 0, "last": i == n - 1, "length": n,
            }
            out.append(engine._render_ast(self.body, local))
        return "".join(out)

    async def arender(self, engine, ctx):
        items = self._iter(engine, ctx)
        n = len(items)
        out = []
        for i, item in enumerate(items):
            local = dict(ctx)
            local[self.var] = item
            local["loop"] = {
                "index": i + 1, "index0": i,
                "first": i == 0, "last": i == n - 1, "length": n,
            }
            out.append(await engine._arender_ast(self.body, local))
        return "".join(out)


class _Include(_Node):
    __slots__ = ("name",)

    def __init__(self, name: str) -> None:
        self.name = name

    def render(self, engine, ctx):
        return engine._render_template(self.name, ctx)

    async def arender(self, engine, ctx):
        return await engine._arender_template(self.name, ctx)


# --------------------------------------------------------------------------- #
# Sync engine
# --------------------------------------------------------------------------- #
class TemplateEngine:
    _TOKEN_RE = re.compile(r"(\{\{.*?\}\}|\{%.*?%\})", re.S)
    _FOR_RE = re.compile(r"^for\s+(\w+)\s+in\s+(.+)$")
    _QUOTED_RE = re.compile(r"""^(['"])(.*)\1$""")
    _PATH_RE = re.compile(r"[A-Za-z_]\w*|\[\d+\]|\[[^\]]+\]")

    FILTERS: dict[str, Callable[[Any], Any]] = {
        "upper":  lambda v: "" if v is None else str(v).upper(),
        "lower":  lambda v: "" if v is None else str(v).lower(),
        "title":  lambda v: "" if v is None else str(v).title(),
        "trim":   lambda v: "" if v is None else str(v).strip(),
        "length": lambda v: 0 if v is None else len(v),
        "int":    lambda v: int(v),
        "float":  lambda v: float(v),
        "str":    lambda v: "" if v is None else str(v),
    }

    def __init__(
        self,
        template_dir: str | Path = "templates",
        autoreload: bool = False,
        autoescape: bool = True,
        max_include_depth: int = 32,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self.template_dir = os.path.realpath(os.fspath(template_dir))
        self.autoreload = autoreload
        self.autoescape = autoescape
        self.max_include_depth = max_include_depth
        self._on_error = on_error or (lambda m: sys.stderr.write(m + "\n"))
        self._cache: dict[str, tuple[str, float]] = {}
        self._ast_cache: dict[str, tuple[list[_Node], float]] = {}
        self._lock = threading.RLock()

    # ---------- errors ----------
    def _err(self, msg: str) -> None:
        self._on_error("[TemplateEngine] " + msg)

    # ---------- load ----------
    def _resolve(self, name: str) -> str:
        path = os.path.realpath(os.path.join(self.template_dir, name))
        try:
            common = os.path.commonpath([path, self.template_dir])
        except ValueError:
            common = None
        if common != self.template_dir:
            raise TemplateError(f"Template path escapes template dir: {name!r}")
        return path

    def _load(self, name: str) -> tuple[str, float]:
        path = self._resolve(name)
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Template not found: {path}")
        mtime = os.path.getmtime(path)
        with self._lock:
            cached = self._cache.get(name)
            if cached and (not self.autoreload or cached[1] == mtime):
                return cached
            with open(path, "r", encoding="utf-8") as f:
                src = f.read()
            self._cache[name] = (src, mtime)
            return src, mtime

    # ---------- tokenize / parse ----------
    def _tokenize(self, src: str) -> list[tuple[str, str]]:
        if "{{" not in src and "{%" not in src:
            return [("text", src)] if src else []
        out: list[tuple[str, str]] = []
        for p in self._TOKEN_RE.split(src):
            if not p:
                continue
            if p.startswith("{{") and p.endswith("}}"):
                out.append(("var", p[2:-2].strip()))
            elif p.startswith("{%") and p.endswith("%}"):
                out.append(("tag", p[2:-2].strip()))
            else:
                out.append(("text", p))
        return out

    def _parse(self, tokens, template_name: str = "") -> list[_Node]:
        root: list[_Node] = []
        # stack entries: (owner_list, close_kind, opened_node_or_None)
        stack: list[tuple[list[_Node], str, Any]] = [(root, "", None)]

        for typ, val in tokens:
            cur = stack[-1][0]

            if typ == "text":
                cur.append(_Text(val))
                continue
            if typ == "var":
                cur.append(_Var(val))
                continue

            # typ == "tag"
            if val.startswith("if "):
                node = _If(val[3:].strip())
                cur.append(node)
                stack.append((node.body, "if", node))
            elif val == "else":
                if len(stack) == 1 or stack[-1][1] != "if":
                    raise TemplateError(f"Unexpected {{% else %}} in {template_name}")
                _, _, if_node = stack.pop()
                stack.append((if_node.else_body, "if_else", if_node))
            elif val == "endif":
                if len(stack) == 1 or stack[-1][1] not in ("if", "if_else"):
                    raise TemplateError(f"Unexpected {{% endif %}} in {template_name}")
                stack.pop()
            elif val.startswith("for "):
                m = self._FOR_RE.match(val)
                if not m:
                    raise TemplateError(f"Invalid for: {val!r} in {template_name}")
                node = _For(m.group(1), m.group(2).strip())
                cur.append(node)
                stack.append((node.body, "for", node))
            elif val == "endfor":
                if len(stack) == 1 or stack[-1][1] != "for":
                    raise TemplateError(f"Unexpected {{% endfor %}} in {template_name}")
                stack.pop()
            elif val.startswith("include "):
                raw = val[8:].strip()
                m = self._QUOTED_RE.match(raw)
                name = m.group(2) if m else raw
                cur.append(_Include(name))
            else:
                raise TemplateError(f"Unknown tag: {val!r} in {template_name}")

        if len(stack) != 1:
            raise TemplateError(f"Unclosed block in template {template_name}")
        return root

    # ---------- expression eval ----------
    def _eval(self, expr: str, ctx: dict) -> Any:
        try:
            return self._eval_inner(expr, ctx)
        except Exception as e:
            self._err(f"error evaluating {expr!r}: {e}")
            return ""

    def _eval_inner(self, expr: str, ctx: dict) -> Any:
        expr = expr.strip()
        if not expr:
            return ""

        if (len(expr) >= 2 and expr[0] == expr[-1] and expr[0] in "'\""):
            return expr[1:-1]

        # boolean ops (lowest precedence)
        m = self._split_op(expr, " or ")
        if m:
            return bool(self._eval_inner(m[0], ctx)) or bool(self._eval_inner(m[1], ctx))
        m = self._split_op(expr, " and ")
        if m:
            return bool(self._eval_inner(m[0], ctx)) and bool(self._eval_inner(m[1], ctx))
        if expr.startswith("not "):
            return not bool(self._eval_inner(expr[4:], ctx))

        for op in ("==", "!=", ">=", "<=", ">", "<"):
            m = self._split_op(expr, op)
            if m:
                l = self._eval_inner(m[0], ctx)
                r = self._eval_inner(m[1], ctx)
                return {
                    "==": l == r, "!=": l != r,
                    ">=": l >= r, "<=": l <= r,
                    ">":  l > r,  "<":  l < r,
                }[op]

        if expr == "True":  return True
        if expr == "False": return False
        if expr == "None":  return None

        for conv in (int, float):
            try:
                return conv(expr)
            except ValueError:
                pass

        return self._resolve_path(expr, ctx)

    @staticmethod
    def _split_op(expr: str, op: str):
        depth = 0
        in_str: str | None = None
        i, n, op_len = 0, len(expr), len(op)
        while i < n:
            c = expr[i]
            if in_str:
                if c == "\\":
                    i += 2
                    continue
                if c == in_str:
                    in_str = None
                i += 1
                continue
            if c in ("'", '"'):
                in_str = c
                i += 1
                continue
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
            elif depth == 0 and expr.startswith(op, i):
                return expr[:i], expr[i + op_len:]
            i += 1
        return None

    def _resolve_path(self, expr: str, ctx: dict) -> Any:
        parts = self._PATH_RE.findall(expr)
        if not parts:
            return None
        val: Any = ctx
        for p in parts:
            if val is None:
                return None
            if p.startswith("["):
                key = p[1:-1]
                try:
                    key = int(key)
                except ValueError:
                    key = key.strip("'\"")
                if isinstance(val, dict):
                    val = val.get(key)
                elif isinstance(val, (list, tuple)) and isinstance(key, int):
                    try:
                        val = val[key]
                    except IndexError:
                        return None
                else:
                    return None
            else:
                if isinstance(val, dict):
                    val = val.get(p)
                else:
                    val = getattr(val, p, None)
        return val

    # ---------- rendering ----------
    def _escape(self, s: str) -> str:
        return (s.replace("&", "&amp;")
                 .replace("<", "&lt;")
                 .replace(">", "&gt;")
                 .replace('"', "&quot;")
                 .replace("'", "&#39;"))

    def _render_var(self, expr: str, ctx: dict) -> str:
        parts = [p.strip() for p in expr.split("|")]
        val = self._eval(parts[0], ctx)
        safe = False
        for f in parts[1:]:
            if not f:
                continue
            if f == "safe":
                safe = True
            elif f.startswith("default(") and f.endswith(")"):
                arg = f[8:-1].strip()
                m = self._QUOTED_RE.match(arg)
                if m:
                    arg = m.group(2)
                if val is None or val == "":
                    val = arg
            elif f.startswith("join(") and f.endswith(")"):
                sep = f[5:-1].strip()
                m = self._QUOTED_RE.match(sep)
                if m:
                    sep = m.group(2)
                try:
                    val = sep.join(str(x) for x in (val or []))
                except TypeError:
                    val = ""
            else:
                fn = self.FILTERS.get(f)
                if fn is None:
                    self._err(f"unknown filter: {f!r}")
                    continue
                try:
                    val = fn(val)
                except Exception as e:
                    self._err(f"filter {f!r} failed: {e}")

        s = "" if val is None else str(val)
        if safe or not self.autoescape:
            return s
        return self._escape(s)

    def _render_ast(self, ast: list[_Node], ctx: dict) -> str:
        return "".join(node.render(self, ctx) for node in ast)

    async def _arender_ast(self, ast: list[_Node], ctx: dict) -> str:
        # последовательно: сохраняет семантику и порядок; при желании — gather
        out = []
        for node in ast:
            out.append(await node.arender(self, ctx))  # type: ignore[arg-type]
        return "".join(out)

    def _render_template(self, name: str, ctx: dict, _depth: int = 0) -> str:
        if _depth > self.max_include_depth:
            raise TemplateError(f"include depth exceeded at {name!r}")
        src, mtime = self._load(name)
        with self._lock:
            cached = self._ast_cache.get(name)
            if cached and (not self.autoreload or cached[1] == mtime):
                ast = cached[0]
            else:
                ast = self._parse(self._tokenize(src), name)
                self._ast_cache[name] = (ast, mtime)
        # контекст для include — копия, чтобы не мутировать
        return self._render_ast(ast, ctx)

    def render(self, template_name: str, **context) -> str:
        return self._render_template(template_name, context)

    def render_string(self, src: str, **context) -> str:
        ast = self._parse(self._tokenize(src), "<string>")
        return self._render_ast(ast, context)

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()
            self._ast_cache.clear()


# --------------------------------------------------------------------------- #
# Async engine
# --------------------------------------------------------------------------- #
class AsyncTemplateEngine(TemplateEngine):
    """
    Полностью асинхронный API поверх TemplateEngine:
      * чтение файлов — через asyncio.to_thread
      * кэш защищён asyncio.Lock (в дополнение к RLock родителя)
      * arender()/arender_string() — корутины
      * include внутри async-рендера идёт через arender_template()
    """

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._aload_locks: dict[str, asyncio.Lock] = {}
        self._aload_lock_guard = threading.Lock()

    def _get_aload_lock(self, name: str) -> asyncio.Lock:
        with self._aload_lock_guard:
            lock = self._aload_locks.get(name)
            if lock is None:
                lock = asyncio.Lock()
                self._aload_locks[name] = lock
            return lock

    async def _aload(self, name: str) -> tuple[str, float]:
        # mtime — быстрый stat, делаем в потоке
        path = self._resolve(name)

        def _stat_and_read():
            if not os.path.isfile(path):
                raise FileNotFoundError(f"Template not found: {path}")
            mtime = os.path.getmtime(path)
            cached = self._cache.get(name)
            if cached and (not self.autoreload or cached[1] == mtime):
                return cached
            with open(path, "r", encoding="utf-8") as f:
                src = f.read()
            entry = (src, mtime)
            self._cache[name] = entry
            return entry

        lock = self._get_aload_lock(name)
        async with lock:
            return await asyncio.to_thread(_stat_and_read)

    async def _arender_template(self, name: str, ctx: dict, _depth: int = 0) -> str:
        if _depth > self.max_include_depth:
            raise TemplateError(f"include depth exceeded at {name!r}")
        src, mtime = await self._aload(name)
        with self._lock:
            cached = self._ast_cache.get(name)
            if cached and (not self.autoreload or cached[1] == mtime):
                ast = cached[0]
            else:
                ast = self._parse(self._tokenize(src), name)
                self._ast_cache[name] = (ast, mtime)
        return await self._arender_ast(ast, ctx)

    async def arender(self, template_name: str, **context) -> str:
        return await self._arender_template(template_name, context)

    async def arender_string(self, src: str, **context) -> str:
        ast = self._parse(self._tokenize(src), "<string>")
        return await self._arender_ast(ast, context)


# --------------------------------------------------------------------------- #
# Convenience
# --------------------------------------------------------------------------- #
_default_engine: TemplateEngine | None = None
_default_async_engine: AsyncTemplateEngine | None = None


def render(template_name: str, **context) -> str:
    global _default_engine
    if _default_engine is None:
        _default_engine = TemplateEngine("templates")
    return _default_engine.render(template_name, **context)


async def arender(template_name: str, **context) -> str:
    global _default_async_engine
    if _default_async_engine is None:
        _default_async_engine = AsyncTemplateEngine("templates")
    return await _default_async_engine.arender(template_name, **context)