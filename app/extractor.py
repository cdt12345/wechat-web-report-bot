"""字段提取：从 HTML（CSS 选择器）或 JSON（路径表达式）中抽取模板变量。

HTML 字段配置（extract.fields 列表中的一项）：
- name: 变量名（必填）
- selector: CSS 选择器；省略时表示当前节点（配合 fields 子字段时可用于整体遍历）
- attr: text（默认）| html | 任意属性名（如 href / src / data-id）
- all: true 时返回所有匹配节点的列表，否则取第一个
- regex: 对取到的字符串做正则匹配；group 指定分组编号（默认有捕获组取第 1 组）
- default: 没取到值时的默认值（all: true 时默认 []）
- fields: 子字段列表；配置后返回“每行一个字典”的列表，适合表格 / 列表页

JSON 字段配置：
- name: 变量名
- path: 路径表达式，支持 a.b、a[0].b、a[*].b、$ 表示整个文档；省略 path 等价于 $
- all / regex / default 的含义同上
"""

from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup
from bs4.element import Tag
from bs4.exceptions import FeatureNotFound

from .errors import ExtractError
from .fetcher import FetchedPage

_PATH_TOKEN = re.compile(r"([^.\[\]]+)|\[(\*|\-?\d+)\]")


def _make_soup(html: str) -> BeautifulSoup:
    """优先使用 lxml（更快、容错更好），没安装时退回标准库 html.parser。"""
    try:
        return BeautifulSoup(html, "lxml")
    except FeatureNotFound:
        return BeautifulSoup(html, "html.parser")


def extract(page: FetchedPage, fields: list[dict[str, Any]]) -> dict[str, Any]:
    """按字段配置从 FetchedPage 中提取数据，返回 {变量名: 值}。"""
    if page.kind == "json":
        result: dict[str, Any] = {}
        for spec in fields:
            result[spec["name"]] = _extract_json_field(page.data, spec)
        return result
    if page.kind == "html":
        soup = _make_soup(page.text or "")
        result = {}
        for spec in fields:
            result[spec["name"]] = _extract_html_field(soup, spec)
        return result
    raise ExtractError(f"未知页面类型：{page.kind}")


# ────────────────────────────── 通用后处理 ──────────────────────────────


def _default(spec: dict[str, Any]) -> Any:
    if "default" in spec:
        return spec["default"]
    return [] if (spec.get("all") or spec.get("fields")) else ""


def _postprocess(value: Any, spec: dict[str, Any]) -> Any:
    pattern = spec.get("regex")
    if pattern and value is not None and not isinstance(value, (list, dict)):
        text = str(value)
        match = re.search(str(pattern), text, re.S)
        if match:
            group = spec.get("group")
            if group is not None:
                text = match.group(int(group))
            elif match.lastindex:
                text = match.group(1)
            else:
                text = match.group(0)
        else:
            return _default(spec)
        value = text
    if value is None:
        return _default(spec)
    if isinstance(value, str) and value == "":
        return _default(spec)
    return value


# ────────────────────────────── HTML ──────────────────────────────


def _select(root: Any, selector: str | None) -> list[Tag]:
    if not selector:
        return [root]
    try:
        return list(root.select(selector))
    except Exception as exc:  # bs4 的选择器语法错误类型因版本而异
        raise ExtractError(f"CSS 选择器无效：{selector!r} -> {exc}") from exc


def _node_value(node: Tag, spec: dict[str, Any]) -> str:
    attr = str(spec.get("attr", "text")).lstrip("@")
    if attr in ("text", "string"):
        value = node.get_text(" ", strip=True)
    elif attr == "html":
        value = node.decode_contents()
    else:
        raw = node.get(attr)
        if isinstance(raw, list):
            value = " ".join(raw)
        else:
            value = raw or ""
    if spec.get("strip", True):
        value = value.strip()
    return value


def _extract_html_field(root: Any, spec: dict[str, Any]) -> Any:
    if spec.get("fields"):
        nodes = _select(root, spec.get("selector"))
        rows: list[dict[str, Any]] = []
        for node in nodes:
            rows.append({sub["name"]: _extract_html_field(node, sub) for sub in spec["fields"]})
        return rows or list(spec.get("default", []))

    nodes = _select(root, spec.get("selector"))
    if spec.get("all"):
        if not nodes:
            return list(spec.get("default", []))
        return [_postprocess(_node_value(node, spec), spec) for node in nodes]

    if not nodes:
        return _default(spec)
    return _postprocess(_node_value(nodes[0], spec), spec)


# ────────────────────────────── JSON ──────────────────────────────


def json_path_get(data: Any, path: str) -> Any:
    """极简 JSON 路径解析：a.b、a[0].b、a[*].b、以 $ 开头也可以。"""
    if path in ("", "$", "$."):
        return data
    if path.startswith("$."):
        path = path[2:]
    elif path.startswith("$"):
        path = path[1:].lstrip(".")

    tokens: list[tuple[str, str]] = []
    for key, idx in _PATH_TOKEN.findall(path):
        if key:
            tokens.append(("key", key))
        else:
            tokens.append(("idx", idx))

    current: Any = data
    for kind, token in tokens:
        if kind == "key":
            if isinstance(current, list):
                current = [
                    item.get(token) if isinstance(item, dict) else None for item in current
                ]
            elif isinstance(current, dict):
                current = current.get(token)
            else:
                return None
        else:
            if token == "*":
                continue  # 后续 key 会自动映射到列表每个元素
            if not isinstance(current, list):
                return None
            try:
                current = current[int(token)]
            except (IndexError, ValueError):
                return None
    return current


def _extract_json_field(root: Any, spec: dict[str, Any]) -> Any:
    if spec.get("fields"):
        raw = json_path_get(root, spec.get("path", "$"))
        if not isinstance(raw, list):
            return list(spec.get("default", []))
        rows: list[dict[str, Any]] = []
        for item in raw:
            rows.append({sub["name"]: _extract_json_field(item, sub) for sub in spec["fields"]})
        return rows or list(spec.get("default", []))

    value = json_path_get(root, str(spec.get("path", "$")))
    if spec.get("all"):
        if value is None:
            return list(spec.get("default", []))
        if isinstance(value, list):
            return [_postprocess(item, spec) for item in value]
        return [_postprocess(value, spec)]
    return _postprocess(value, spec)
