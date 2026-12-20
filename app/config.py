"""配置加载与校验。

配置文件为 YAML，字符串中可以使用 ${ENV_VAR} 或 ${ENV_VAR:-默认值} 引用环境变量，
这样可以把 webhook key、cookie 等敏感信息放在环境变量或 .env 里，而不是提交到仓库。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError

_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")
_VALID_SEND_AS = ("text", "image")
_VALID_SOURCE_TYPES = ("html", "json", "playwright")


def _expand_str(value: str) -> str:
    def repl(match: re.Match[str]) -> str:
        name, default = match.group(1), match.group(2)
        env = os.environ.get(name)
        if env is not None and env != "":
            return env
        if default is not None:
            return default
        raise ConfigError(f"环境变量 {name} 未设置（也可以写成 ${{{name}:-默认值}}）")

    return _ENV_PATTERN.sub(repl, value)


def expand_env(obj: Any) -> Any:
    """递归展开配置中的 ${VAR} 占位符。"""
    if isinstance(obj, str):
        return _expand_str(obj)
    if isinstance(obj, list):
        return [expand_env(item) for item in obj]
    if isinstance(obj, dict):
        return {key: expand_env(val) for key, val in obj.items()}
    return obj


@dataclass
class JobConfig:
    id: str
    source: dict[str, Any]
    fields: list[dict[str, Any]]
    template: Path
    targets: list[dict[str, Any]]
    schedule: str | None = None
    enabled: bool = True
    send_as: str = "text"
    image_template: Path | None = None
    image_width: int = 750
    options: dict[str, Any] = field(default_factory=dict)


@dataclass
class AppConfig:
    base_dir: Path
    path: Path
    timezone: str
    state_file: Path
    log_dir: Path
    senders: dict[str, dict[str, Any]]
    jobs: list[JobConfig]

    def job(self, job_id: str) -> JobConfig:
        for job in self.jobs:
            if job.id == job_id:
                return job
        known = ", ".join(j.id for j in self.jobs) or "（无）"
        raise ConfigError(f"找不到 job：{job_id}（已配置：{known}）")

    def sender_cfg(self, name: str) -> dict[str, Any]:
        if name not in self.senders:
            known = ", ".join(self.senders) or "（无）"
            raise ConfigError(f"找不到 sender：{name}（已配置：{known}）")
        return self.senders[name]


def _resolve(base_dir: Path, raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else (base_dir / path).resolve()


def _validate_fields(
    fields: Any, job_id: str, where: str = "extract.fields", *, nested: bool = False
) -> None:
    if not isinstance(fields, list) or not fields:
        raise ConfigError(f"[{job_id}] {where} 必须是非空列表")
    for idx, spec in enumerate(fields):
        label = f"[{job_id}] {where}[{idx}]"
        if not isinstance(spec, dict):
            raise ConfigError(f"{label} 必须是映射")
        if not spec.get("name"):
            raise ConfigError(f"{label} 缺少 name")
        if spec.get("fields") is not None:
            _validate_fields(spec["fields"], job_id, f"{where}[{idx}].fields", nested=True)
        elif not nested and not spec.get("selector") and not spec.get("path"):
            # 顶层字段必须说明从哪里取值；嵌套子字段省略 selector/path 表示“当前节点”
            raise ConfigError(f"{label}（{spec.get('name')}）需要 selector（HTML）或 path（JSON）之一")
        if "group" in spec and not spec.get("regex"):
            raise ConfigError(f"{label} 指定了 group 但没有 regex")


def _parse_job(item: Any, base_dir: Path, senders: dict[str, Any]) -> JobConfig:
    if not isinstance(item, dict):
        raise ConfigError("jobs 里的每一项都必须是映射")
    job_id = str(item.get("id") or "").strip()
    if not job_id:
        raise ConfigError("每个 job 都必须有 id")

    source = item.get("source")
    if not isinstance(source, dict):
        raise ConfigError(f"[{job_id}] 缺少 source")
    if not source.get("url") and not source.get("file"):
        raise ConfigError(f"[{job_id}] source 必须提供 url 或 file")
    stype = source.get("type", "html")
    if stype not in _VALID_SOURCE_TYPES:
        raise ConfigError(
            f"[{job_id}] 不支持的 source.type：{stype}（可选：{' / '.join(_VALID_SOURCE_TYPES)}）"
        )
    if source.get("storage_state"):
        source["storage_state"] = str(_resolve(base_dir, source["storage_state"]))

    extract_cfg = item.get("extract")
    if not isinstance(extract_cfg, dict) or not extract_cfg.get("fields"):
        raise ConfigError(f"[{job_id}] 缺少 extract.fields")
    _validate_fields(extract_cfg["fields"], job_id)

    template_raw = item.get("template")
    if not template_raw:
        raise ConfigError(f"[{job_id}] 缺少 template")
    template = _resolve(base_dir, template_raw)
    if not template.exists():
        raise ConfigError(f"[{job_id}] 模板文件不存在：{template}")

    send_as = item.get("send_as", "text")
    if send_as not in _VALID_SEND_AS:
        raise ConfigError(f"[{job_id}] 不支持的 send_as：{send_as}（可选：text / image）")
    image_template = None
    if item.get("image_template"):
        image_template = _resolve(base_dir, item["image_template"])
        if not image_template.exists():
            raise ConfigError(f"[{job_id}] 图片模板文件不存在：{image_template}")
    if send_as == "image" and image_template is None:
        raise ConfigError(f"[{job_id}] send_as=image 时必须配置 image_template")

    targets = item.get("targets")
    if not isinstance(targets, list) or not targets:
        raise ConfigError(f"[{job_id}] 至少配置一个 targets 项（sender + to）")
    for idx, target in enumerate(targets):
        if not isinstance(target, dict) or not target.get("sender"):
            raise ConfigError(f"[{job_id}] targets[{idx}] 缺少 sender")
        if target["sender"] not in senders:
            known = ", ".join(senders) or "（无）"
            raise ConfigError(
                f"[{job_id}] targets[{idx}] 引用了未定义的 sender：{target['sender']}（已定义：{known}）"
            )

    options = item.get("options") or {}
    if not isinstance(options, dict):
        raise ConfigError(f"[{job_id}] options 必须是映射")

    return JobConfig(
        id=job_id,
        source=source,
        fields=extract_cfg["fields"],
        template=template,
        targets=targets,
        schedule=item.get("schedule"),
        enabled=bool(item.get("enabled", True)),
        send_as=send_as,
        image_template=image_template,
        image_width=int(item.get("image_width", 750)),
        options=options,
    )


def load_config(path: str | Path = "config.yaml") -> AppConfig:
    """读取并校验配置文件，返回 AppConfig。"""
    config_path = Path(path).expanduser().resolve()
    if not config_path.exists():
        raise ConfigError(
            f"找不到配置文件：{config_path}\n"
            "可以先执行 `python -m app init` 从 config.example.yaml 复制一份。"
        )
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"配置文件不是合法的 YAML：{exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError("配置文件顶层必须是映射（key: value）")

    raw = expand_env(raw)
    base_dir = config_path.parent

    senders = raw.get("senders") or {}
    if not isinstance(senders, dict):
        raise ConfigError("senders 必须是映射")
    for name, sender_cfg in senders.items():
        if not isinstance(sender_cfg, dict) or not sender_cfg.get("type"):
            raise ConfigError(f"sender `{name}` 缺少 type")

    jobs_raw = raw.get("jobs") or []
    if not isinstance(jobs_raw, list):
        raise ConfigError("jobs 必须是列表")
    jobs: list[JobConfig] = []
    seen: set[str] = set()
    for item in jobs_raw:
        job = _parse_job(item, base_dir, senders)
        if job.id in seen:
            raise ConfigError(f"job id 重复：{job.id}")
        seen.add(job.id)
        jobs.append(job)
    if not jobs:
        raise ConfigError("至少需要配置一个 job")

    return AppConfig(
        base_dir=base_dir,
        path=config_path,
        timezone=str(raw.get("timezone", "Asia/Shanghai")),
        state_file=_resolve(base_dir, str(raw.get("state_file", "state/state.json"))),
        log_dir=_resolve(base_dir, str(raw.get("log_dir", "logs"))),
        senders=senders,
        jobs=jobs,
    )
