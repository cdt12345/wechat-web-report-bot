"""任务流水线：抓取 → 提取 → 校验 → 渲染 → 去重 → 发送 → 记录状态。"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import AppConfig, JobConfig
from .errors import ExtractError, FetchError, RenderError, SendError
from .extractor import extract
from .fetcher import fetch
from .renderer import build_context, make_meta, render_image, render_text
from .senders import get_sender
from .state import StateStore
from .utils import atomic_write_text, now_in_tz, sha256_text

logger = logging.getLogger("webreport.pipeline")


@dataclass
class RunOutcome:
    job_id: str
    status: str  # success | skipped | preview | failed
    detail: str = ""
    rendered: str = ""
    image_path: Path | None = None
    deliveries: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status in ("success", "skipped", "preview")


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, (list, dict)):
        return len(value) == 0
    return False


def _notify_failure(config: AppConfig, job: JobConfig, message: str, now: Any) -> None:
    """失败通知（可选）：options.fail_notify: {sender: me, to: 文件传输助手}。"""
    notify = (job.options or {}).get("fail_notify")
    if not isinstance(notify, dict) or not notify.get("sender"):
        return
    try:
        sender = get_sender(notify["sender"], config)
        sender.send_text(
            notify.get("to"),
            f"⚠️ 任务 `{job.id}` 执行失败（{now:%Y-%m-%d %H:%M}）\n{message}",
        )
    except Exception as exc:  # 通知失败不能影响主流程
        logger.error("[%s] 发送失败通知时出错：%s", job.id, exc)


def _fail(
    config: AppConfig, job: JobConfig, state: StateStore, now: Any, message: str
) -> RunOutcome:
    logger.error("[%s] %s", job.id, message)
    stamp = now.isoformat(timespec="seconds")
    state.record(job.id, last_run=stamp, last_checked=stamp, last_status="failed", last_error=message)
    _notify_failure(config, job, message, now)
    return RunOutcome(job.id, "failed", message)


def _fetch_with_retry(job: JobConfig, config: AppConfig, retries: int, delay: float) -> Any:
    last_error = ""
    for attempt in range(retries + 1):
        try:
            return fetch(job.source, config.base_dir)
        except FetchError as exc:
            last_error = str(exc)
            if attempt < retries:
                logger.warning(
                    "[%s] 抓取失败（第 %d/%d 次）：%s，%.0f 秒后重试",
                    job.id, attempt + 1, retries + 1, last_error, delay,
                )
                time.sleep(delay)
    raise FetchError(last_error)


def run_job(
    config: AppConfig,
    job: JobConfig,
    *,
    dry_run: bool = False,
    force: bool = False,
    sender_names: list[str] | None = None,
) -> RunOutcome:
    """执行单个 job，返回 RunOutcome；不会向调用方抛业务异常（错误都记录在 outcome 中）。"""
    state = StateStore(config.state_file)
    now = now_in_tz(config.timezone)
    options = job.options or {}
    retries = max(0, int(options.get("retry", 2)))
    delay = float(options.get("retry_delay", 5))

    if not job.enabled and not dry_run and not force:
        return RunOutcome(job.id, "skipped", "job 已禁用（enabled: false）")

    # 1. 抓取
    try:
        page = _fetch_with_retry(job, config, retries, delay)
    except FetchError as exc:
        return _fail(config, job, state, now, f"抓取失败：{exc}")

    # 2. 字段提取
    try:
        data = extract(page, job.fields)
    except ExtractError as exc:
        return _fail(config, job, state, now, f"字段提取失败：{exc}")

    missing = [name for name in (options.get("required_fields") or []) if _is_blank(data.get(name))]
    if missing:
        return _fail(config, job, state, now, f"必填字段为空：{', '.join(missing)}（页面结构可能已变化）")

    # 3. 模板渲染
    meta = make_meta(job.id, page.url, now)
    context = build_context(data, meta)
    try:
        text = render_text(job.template, context)
    except RenderError as exc:
        return _fail(config, job, state, now, f"文本模板渲染失败：{exc}")

    image_path: Path | None = None
    if job.send_as == "image":
        image_path = config.state_file.parent / "output" / f"{job.id}-{now:%Y%m%d-%H%M%S}.png"
        try:
            render_image(job.image_template, context, image_path, width=job.image_width)
        except RenderError as exc:
            return _fail(config, job, state, now, f"图片卡片渲染失败：{exc}")

    # 4. 预览模式 / 去重
    content_hash = sha256_text(job.id + "\x00" + text)
    prev = state.get(job.id)
    stamp = now.isoformat(timespec="seconds")
    if dry_run:
        preview_text = config.state_file.parent / "preview" / f"{job.id}.txt"
        atomic_write_text(preview_text, text)
        state.record(job.id, last_preview=str(preview_text), last_checked=stamp)
        detail = f"dry-run 完成，预览已写入 {preview_text}"
        if image_path is not None:
            detail += f"；图片已生成 {image_path}"
        logger.info("[%s] %s", job.id, detail)
        return RunOutcome(job.id, "preview", detail, text, image_path)

    skip_unchanged = bool(options.get("skip_if_unchanged", True))
    if (
        skip_unchanged
        and not force
        and prev.get("last_hash") == content_hash
        and prev.get("last_status") == "success"
    ):
        state.record(job.id, last_checked=stamp)
        logger.info("[%s] 内容与上次成功发送的一致，跳过发送", job.id)
        return RunOutcome(job.id, "skipped", "内容未变化，跳过发送", text, image_path)

    # 5. 发送
    targets = [t for t in job.targets if not sender_names or t["sender"] in sender_names]
    if not targets:
        return _fail(config, job, state, now, f"没有匹配的 targets（过滤条件：{sender_names}）")

    deliveries: list[str] = []
    errors: list[str] = []
    for target in targets:
        sender = get_sender(target["sender"], config)
        to = target.get("to")
        use_file = job.send_as == "image" and sender.supports_file and image_path is not None
        if job.send_as == "image" and not sender.supports_file:
            logger.info("[%s] sender `%s` 不支持图片，降级发送文本", job.id, target["sender"])
        detail = ""
        error = ""
        for attempt in range(retries + 1):
            try:
                if use_file:
                    detail = sender.send_file(to, image_path)
                else:
                    detail = sender.send_text(to, text)
                error = ""
                break
            except SendError as exc:
                error = str(exc)
                if attempt < retries:
                    logger.warning(
                        "[%s] 发送失败（第 %d/%d 次）：%s，%.0f 秒后重试",
                        job.id, attempt + 1, retries + 1, error, delay,
                    )
                    time.sleep(delay)
        if error:
            errors.append(f"{target['sender']}→{to or '-'}: {error}")
        else:
            deliveries.append(detail or f"{target['sender']}→{to or '-'}")

    if errors:
        message = "发送失败：" + "；".join(errors)
        if deliveries:
            message += f"（已成功：{', '.join(deliveries)}）"
        logger.error("[%s] %s", job.id, message)
        state.record(job.id, last_run=stamp, last_checked=stamp, last_status="failed", last_error=message)
        _notify_failure(config, job, message, now)
        return RunOutcome(job.id, "failed", message, text, image_path, deliveries)

    state.record(
        job.id,
        last_hash=content_hash,
        last_run=stamp,
        last_checked=stamp,
        last_status="success",
        last_error=None,
    )
    logger.info("[%s] 发送成功：%s", job.id, "，".join(deliveries))
    return RunOutcome(job.id, "success", "发送成功", text, image_path, deliveries)
