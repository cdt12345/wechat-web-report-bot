"""控制台通道：不真正发送，只打印内容。用于 dry-run 之外的本地联调。"""

from __future__ import annotations

from pathlib import Path

from .base import BaseSender


class ConsoleSender(BaseSender):
    type_name = "console"
    supports_file = True

    def send_text(self, to: str | None, text: str) -> str:
        print("=" * 60)
        print(f"[console → {to or '(未指定接收人)'}]")
        print(text)
        print("=" * 60)
        return f"console→{to or '-'}"

    def send_file(self, to: str | None, path: Path) -> str:
        print("=" * 60)
        print(f"[console → {to or '(未指定接收人)'}] 文件：{path}")
        print("=" * 60)
        return f"console→{to or '-'}（文件）"
