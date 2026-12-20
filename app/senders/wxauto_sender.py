"""wxauto 通道：Windows 桌面微信 3.9.x 客户端自动化（基于 UIAutomation）。

安装：pip install wxauto
限制：
- 仅 Windows，微信客户端需为 3.9.x 并保持登录、窗口可用（锁屏 / 最小化到托盘通常也能工作，但远程桌面断开可能失败）。
- who 必须是微信里能搜索到的备注名 / 昵称 / 群聊名称，建议先用“文件传输助手”自测。
- 属于非官方 UI 自动化，存在版本失效与账号风控风险，仅建议低频、小范围使用。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..errors import SendError
from .base import BaseSender, require_target


class WxAutoSender(BaseSender):
    type_name = "wxauto"
    supports_file = True

    def __init__(self, name: str, cfg: dict[str, Any], base_dir: Path):
        super().__init__(name, cfg, base_dir)
        self._wx: Any = None

    def _client(self) -> Any:
        if self._wx is None:
            try:
                from wxauto import WeChat  # type: ignore
            except Exception as exc:  # pragma: no cover - 依赖本机环境
                raise SendError(
                    "导入 wxauto 失败：请先执行 `pip install wxauto`，并确认微信客户端为 3.9.x（4.x 请改用 type: wechatauto）"
                ) from exc
            try:
                self._wx = WeChat()
            except Exception as exc:  # pragma: no cover
                raise SendError(f"初始化 wxauto 失败（请确认微信已登录、桌面未锁屏）：{exc}") from exc
        return self._wx

    def send_text(self, to: str | None, text: str) -> str:
        target = require_target(to, self.name)
        wx = self._client()
        try:  # pragma: no cover - 依赖本机环境
            ret = wx.SendMsg(text, target)
        except Exception as exc:
            raise SendError(f"wxauto 发送文本失败（→{target}）：{exc}") from exc
        if ret is False:
            raise SendError(f"wxauto 返回失败（→{target}），请确认名称与微信中完全一致")
        return f"wxauto→{target}"

    def send_file(self, to: str | None, path: Path) -> str:
        target = require_target(to, self.name)
        wx = self._client()
        try:  # pragma: no cover
            ret = wx.SendFiles(str(path), target)
        except Exception as exc:
            raise SendError(f"wxauto 发送文件失败（→{target}）：{exc}") from exc
        if ret is False:
            raise SendError(f"wxauto 发送文件返回失败（→{target}）")
        return f"wxauto→{target}（文件）"
