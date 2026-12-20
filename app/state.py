"""运行状态存储（JSON 文件）：记录每个 job 上次成功发送的内容哈希，用于“内容未变化不重复发”。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .utils import atomic_write_text


class StateStore:
    def __init__(self, path: Path):
        self.path = path
        self._data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"jobs": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"jobs": {}}
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), dict):
            return {"jobs": {}}
        return data

    def get(self, job_id: str) -> dict[str, Any]:
        return dict(self._data["jobs"].get(job_id, {}))

    def record(self, job_id: str, **fields: Any) -> None:
        entry = self._data["jobs"].setdefault(job_id, {})
        entry.update(fields)
        atomic_write_text(self.path, json.dumps(self._data, ensure_ascii=False, indent=2))
