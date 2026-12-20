"""wechatauto 通道：适配微信 4.x 客户端（wechatauto-replica 项目，wxauto 风格接口）。

安装：pip install wechatauto-replica
调用：wechatauto.guia.quick_send / quick_send_file，to 支持昵称、备注名、wxid、群名或群 id。
注意：发送依赖桌面 UI 操作，窗口锁屏 / 无响应会失败；请先在“文件传输助手”上验证。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..errors import SendError
from .base import BaseSender, require_target


class WeChatAutoSender(BaseSender):
    type_name = "wechatauto"
    supports_file = True

    def __init__(self, name: str, cfg: dict[str, Any], base_dir: Path):
        super().__init__(name, cfg, base_dir)
        self.verify = bool(cfg.get("verify", True))

    def _quick_send(self, text: str, target: str) -> Any:  # pragma: no cover - 依赖本机环境
        try:
            from wechatauto.guia import quick_send  # type: ignore
        except Exception as exc:
            raise SendError(
                "导入 wechatauto 失败：微信 4.x 请先执行 `pip install wechatauto-replica`"
            ) from exc
        try:
            return quick_send(text, target, verify=self.verify)
        except TypeError:
            return quick_send(text, target)

    def send_text(self, to: str | None, text: str) -> str:
        target = require_target(to, self.name)
        try:  # pragma: no cover
            self._quick_send(text, target)
        except SendError:
            raise
        except Exception as exc:
            raise SendError(f"wechatauto 发送文本失败（→{target}）：{exc}") from exc
        return f"wechatauto→{target}"

    def send_file(self, to: str | None, path: Path) -> str:  # pragma: no cover
        target = require_target(to, self.name)
        try:
            from wechatauto.guia import quick_send_file  # type: ignore
        except Exception as exc:
            raise SendError("导入 wechatauto 失败：请先执行 `pip install wechatauto-replica`") from exc
        try:
            quick_send_file(str(path), target)
        except Exception as exc:
            raise SendError(f"wechatauto 发送文件失败（→{target}）：{exc}") from exc
        return f"wechatauto→{target}（文件）"
