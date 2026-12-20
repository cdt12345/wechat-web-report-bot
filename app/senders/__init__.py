"""发送通道注册表：通过配置里的 type 创建对应 Sender，并按名称缓存实例（wxauto 需要单例）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..config import AppConfig
from ..errors import ConfigError
from .base import BaseSender
from .console import ConsoleSender
from .wechatauto_sender import WeChatAutoSender
from .wecom import WeComWebhookSender
from .wxauto_sender import WxAutoSender

SENDER_TYPES: dict[str, type[BaseSender]] = {
    "console": ConsoleSender,
    "wxauto": WxAutoSender,
    "wechatauto": WeChatAutoSender,
    "wecom_webhook": WeComWebhookSender,
}

_CACHE: dict[tuple[str, str], BaseSender] = {}


def clear_sender_cache() -> None:
    _CACHE.clear()


def get_sender(name: str, config: AppConfig, *, use_cache: bool = True) -> BaseSender:
    cfg = config.sender_cfg(name)
    stype = cfg.get("type")
    if stype not in SENDER_TYPES:
        known = ", ".join(SENDER_TYPES)
        raise ConfigError(f"sender `{name}` 的 type={stype!r} 不受支持（可选：{known}）")
    key = (str(config.base_dir), name)
    if use_cache and key in _CACHE:
        return _CACHE[key]
    sender = SENDER_TYPES[stype](name, cfg, config.base_dir)
    if use_cache:
        _CACHE[key] = sender
    return sender
