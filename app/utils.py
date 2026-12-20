"""零散工具函数：哈希、时间、原子写入、文本分片、日志初始化。"""

from __future__ import annotations

import hashlib
import logging
import os
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .errors import ConfigError


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def now_in_tz(tz_name: str) -> datetime:
    try:
        return datetime.now(ZoneInfo(tz_name))
    except ZoneInfoNotFoundError as exc:
        raise ConfigError(f"无效的时区：{tz_name}（例如 Asia/Shanghai）") from exc


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def chunk_text(text: str, max_bytes: int) -> list[str]:
    """按 UTF-8 字节数把长文本切成多段，优先在换行处断开。

    企业微信群机器人 webhook 对 text 限制 2048 字节、markdown 限制 4096 字节，
    超过限制会直接报错，因此发送前需要分片。
    """
    if max_bytes < 64:
        raise ValueError("max_bytes 太小")
    if len(text.encode("utf-8")) <= max_bytes:
        return [text]

    chunks: list[str] = []
    current: list[str] = []
    current_bytes = 0

    def flush() -> None:
        nonlocal current, current_bytes
        if current:
            chunks.append("".join(current).rstrip("\n"))
            current = []
            current_bytes = 0

    for paragraph in text.splitlines(keepends=True):
        p_bytes = len(paragraph.encode("utf-8"))
        if current_bytes + p_bytes <= max_bytes:
            current.append(paragraph)
            current_bytes += p_bytes
            continue
        flush()
        if p_bytes <= max_bytes:
            current.append(paragraph)
            current_bytes = p_bytes
            continue
        # 单行本身就超长：按字符逐段切
        piece: list[str] = []
        piece_bytes = 0
        for ch in paragraph:
            ch_bytes = len(ch.encode("utf-8"))
            if piece_bytes + ch_bytes > max_bytes:
                chunks.append("".join(piece))
                piece = []
                piece_bytes = 0
            piece.append(ch)
            piece_bytes += ch_bytes
        if piece:
            current = piece
            current_bytes = piece_bytes
    flush()
    return [c for c in chunks if c.strip()] or [text[:max_bytes]]


def setup_logging(log_dir: Path, verbose: bool = False) -> logging.Logger:
    """初始化 root logger：控制台 + 轮转日志文件 logs/app.log。"""
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")

    console = logging.StreamHandler()
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    console.setFormatter(fmt)
    root.addHandler(console)

    file_handler = RotatingFileHandler(
        log_dir / "app.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8"
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)

    return logging.getLogger("webreport")
