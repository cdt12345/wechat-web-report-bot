"""网页 / 接口抓取。

支持三种 source.type：
- html：httpx 直接请求，得到 HTML 文本（静态页面、服务端渲染页面）。
- json：httpx 请求并解析 JSON（公开 API、页面内嵌接口）。
- playwright：用 Chromium 无头浏览器渲染后再取 DOM（SPA、需要滚动/等待/登录态的页面）。

另外支持 source.file 直接读取本地 HTML / JSON 文件，便于离线调试与单元测试。
"""

from __future__ import annotations

import json as jsonlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from .errors import FetchError

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_META_CHARSET = re.compile(rb"""charset\s*=\s*["']?\s*([A-Za-z0-9_\-]+)""", re.I)


@dataclass
class FetchedPage:
    url: str
    kind: str  # "html" | "json"
    text: str | None = None
    data: Any = None
    status_code: int = 0


def _detect_encoding(content: bytes, header_encoding: str | None) -> str:
    if header_encoding:
        return header_encoding
    match = _META_CHARSET.search(content[:4096])
    if match:
        try:
            return match.group(1).decode("ascii")
        except UnicodeDecodeError:
            pass
    return "utf-8"


def _parse_json(text: str, url: str) -> Any:
    try:
        return jsonlib.loads(text)
    except jsonlib.JSONDecodeError as exc:
        raise FetchError(f"响应不是合法 JSON（{url}）：{exc}") from exc


def fetch(source: dict[str, Any], base_dir: Path) -> FetchedPage:
    """按 source 配置抓取页面，返回统一的 FetchedPage。"""
    if source.get("file"):
        return _fetch_file(source, base_dir)

    url = source.get("url")
    if not url:
        raise FetchError("source 必须提供 url 或 file")
    stype = source.get("type", "html")
    if stype in ("html", "json"):
        return _fetch_http(url, source, stype)
    if stype == "playwright":
        return _fetch_playwright(url, source, base_dir)
    raise FetchError(f"不支持的 source.type：{stype}")


def _fetch_file(source: dict[str, Any], base_dir: Path) -> FetchedPage:
    raw_path = Path(source["file"]).expanduser()
    path = raw_path if raw_path.is_absolute() else base_dir / raw_path
    if not path.exists():
        raise FetchError(f"本地文件不存在：{path}")
    text = path.read_text(encoding=source.get("encoding") or "utf-8")
    kind = source.get("type", "html")
    if kind == "json":
        return FetchedPage(url=path.as_uri(), kind="json", text=text, data=_parse_json(text, str(path)))
    return FetchedPage(url=path.as_uri(), kind="html", text=text)


def _fetch_http(url: str, source: dict[str, Any], kind: str) -> FetchedPage:
    headers = {"User-Agent": DEFAULT_UA}
    headers.update(source.get("headers") or {})
    method = str(source.get("method", "GET")).upper()
    timeout = float(source.get("timeout", 20))
    try:
        with httpx.Client(follow_redirects=True, timeout=timeout, headers=headers) as client:
            resp = client.request(
                method,
                url,
                params=source.get("params"),
                json=source.get("json"),
                data=source.get("data"),
            )
    except httpx.HTTPError as exc:
        raise FetchError(f"请求失败：{url} -> {type(exc).__name__}: {exc}") from exc

    if resp.status_code >= 400:
        raise FetchError(f"响应异常：HTTP {resp.status_code}（{url}）")

    explicit_encoding = source.get("encoding")
    if explicit_encoding:
        text = resp.content.decode(str(explicit_encoding), errors="replace")
    else:
        header_ct = resp.headers.get("content-type", "")
        header_enc = None
        if "charset=" in header_ct.lower():
            header_enc = header_ct.lower().split("charset=", 1)[1].split(";")[0].strip()
        text = resp.content.decode(_detect_encoding(resp.content, header_enc), errors="replace")

    if kind == "json":
        return FetchedPage(url=str(resp.url), kind="json", text=text, data=_parse_json(text, url), status_code=resp.status_code)
    return FetchedPage(url=str(resp.url), kind="html", text=text, status_code=resp.status_code)


def _fetch_playwright(url: str, source: dict[str, Any], base_dir: Path) -> FetchedPage:
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover - 取决于可选依赖
        raise FetchError(
            "source.type=playwright 需要安装 Playwright：\n"
            "  pip install playwright\n"
            "  playwright install chromium"
        ) from exc

    headless = bool(source.get("headless", True))
    timeout_ms = int(float(source.get("timeout", 30)) * 1000)
    wait_until = str(source.get("wait_until", "load"))
    storage_state = source.get("storage_state")
    html = ""
    status = 0

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=headless)
            ctx_kwargs: dict[str, Any] = {
                "viewport": {
                    "width": int(source.get("viewport_width", 1280)),
                    "height": int(source.get("viewport_height", 800)),
                },
                "locale": str(source.get("locale", "zh-CN")),
            }
            if source.get("user_agent"):
                ctx_kwargs["user_agent"] = source["user_agent"]
            if storage_state:
                state_path = Path(storage_state)
                if state_path.exists():
                    ctx_kwargs["storage_state"] = str(state_path)
                elif source.get("require_storage_state", False):
                    raise FetchError(
                        f"登录态文件不存在：{state_path}（先执行 `python -m app login --config ...` 或手动放置）"
                    )
            context = browser.new_context(**ctx_kwargs)
            page = context.new_page()
            try:
                resp = page.goto(url, wait_until=wait_until, timeout=timeout_ms)
                if source.get("wait_selector"):
                    page.wait_for_selector(source["wait_selector"], timeout=timeout_ms)
                if source.get("wait_ms"):
                    page.wait_for_timeout(int(source["wait_ms"]))
                status = resp.status if resp is not None else 0
                if status >= 400:
                    raise FetchError(f"响应异常：HTTP {status}（{url}）")
                html = page.content()
                if storage_state and source.get("save_storage_state", True):
                    state_path = Path(storage_state)
                    state_path.parent.mkdir(parents=True, exist_ok=True)
                    context.storage_state(path=str(state_path))
            finally:
                context.close()
                browser.close()
    except FetchError:
        raise
    except PlaywrightError as exc:
        raise FetchError(f"Playwright 抓取失败：{url} -> {exc}") from exc

    return FetchedPage(url=url, kind="html", text=html, status_code=status)
