"""发送通道基类。新增通道只需继承 BaseSender 并在 registry 里注册。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..errors import SendError


def require_target(to: str | None, sender_name: str) -> str:
    target = (to or "").strip()
    if not target:
        raise SendError(f"sender `{sender_name}` 需要在 targets 里配置 to（好友备注名 / 群名）")
    return target


class BaseSender:
    type_name = "base"
    supports_file = False

    def __init__(self, name: str, cfg: dict[str, Any], base_dir: Path):
        self.name = name
        self.cfg = cfg
        self.base_dir = base_dir

    def send_text(self, to: str | None, text: str) -> str:
        """发送文本，成功返回简短描述，失败抛出 SendError。"""
        raise NotImplementedError

    def send_file(self, to: str | None, path: Path) -> str:
        raise SendError(f"sender `{self.name}`（{self.type_name}）不支持发送文件 / 图片")
