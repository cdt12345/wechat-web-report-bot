"""模板渲染：Jinja2 文本模板（Markdown / 纯文本）与可选的 HTML→PNG 图片卡片。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateError

from .errors import RenderError

_WEEKDAYS = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]


@dataclass
class RenderResult:
    text: str
    image_path: Path | None = None


def make_meta(job_id: str, url: str, now: datetime) -> dict[str, Any]:
    """模板中可通过 {{ meta.xxx }} 访问的运行信息。"""
    return {
        "job_id": job_id,
        "job": job_id,
        "url": url,
        "run_at": now.isoformat(timespec="seconds"),
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M"),
        "weekday": _WEEKDAYS[now.weekday()],
    }


def build_context(data: dict[str, Any], meta: dict[str, Any]) -> dict[str, Any]:
    """字段变量放到顶层（{{ title }}），同时保留 {{ data.title }} 与 {{ meta.date }}。"""
    context: dict[str, Any] = dict(data)
    context["data"] = data
    context["meta"] = meta
    return context


def _filter_dt(value: Any, fmt: str = "%Y-%m-%d %H:%M") -> str:
    if isinstance(value, datetime):
        return value.strftime(fmt)
    return str(value)


def _make_env(template_path: Path, autoescape: bool) -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(template_path.parent)),
        autoescape=autoescape,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )
    env.filters["dt"] = _filter_dt
    return env


def render_text(template_path: Path, context: dict[str, Any]) -> str:
    """渲染 Markdown / 纯文本模板；模板里引用了不存在的变量会直接报错，避免静默发出空消息。"""
    try:
        env = _make_env(template_path, autoescape=False)
        template = env.get_template(template_path.name)
        text = template.render(**context).strip()
    except TemplateError as exc:
        raise RenderError(f"模板渲染失败（{template_path.name}）：{exc}") from exc
    if not text:
        raise RenderError(f"模板渲染结果为空（{template_path.name}），请检查模板内容")
    return text


def render_image(
    html_template: Path,
    context: dict[str, Any],
    out_path: Path,
    width: int = 750,
    scale: int = 2,
) -> Path:
    """把 HTML 模板渲染成 PNG 图片（需要 Playwright + Chromium）。"""
    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RenderError(
            "send_as=image 需要安装 Playwright：pip install playwright && playwright install chromium"
        ) from exc

    try:
        env = _make_env(html_template, autoescape=True)
        html = env.get_template(html_template.name).render(**context)
    except TemplateError as exc:
        raise RenderError(f"图片模板渲染失败（{html_template.name}）：{exc}") from exc

    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(
                viewport={"width": int(width), "height": 800}, device_scale_factor=int(scale)
            )
            try:
                page.set_content(html, wait_until="load")
                page.wait_for_timeout(300)
                page.screenshot(path=str(out_path), full_page=True)
            finally:
                page.close()
                browser.close()
    except PlaywrightError as exc:
        raise RenderError(f"HTML 卡片截图失败：{exc}") from exc
    return out_path
