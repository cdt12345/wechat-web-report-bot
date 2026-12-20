import json
from pathlib import Path

import pytest

from app.extractor import extract, json_path_get
from app.fetcher import FetchedPage

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def html_page():
    return FetchedPage(
        url="file://sample.html",
        kind="html",
        text=(FIX / "sample.html").read_text(encoding="utf-8"),
    )


@pytest.fixture
def json_page():
    return FetchedPage(
        url="file://sample.json",
        kind="json",
        data=json.loads((FIX / "sample.json").read_text(encoding="utf-8")),
    )


# ────────────────────────────── HTML ──────────────────────────────


def test_html_scalar_text_and_attrs(html_page):
    data = extract(
        html_page,
        [
            {"name": "title", "selector": "h1.page-title"},
            {"name": "link", "selector": "li.quote a.detail", "attr": "href"},
            {"name": "code", "selector": "li.quote", "attr": "data-code"},
        ],
    )
    assert data == {
        "title": "不锈钢 304 冷轧报价",
        "link": "/quote/304",
        "code": "304",
    }


def test_html_regex_group(html_page):
    data = extract(
        html_page,
        [
            {
                "name": "updated",
                "selector": ".updated",
                "regex": r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})",
            }
        ],
    )
    assert data["updated"] == "2026-12-20 08:00:00"


def test_html_regex_no_match_falls_back_to_default(html_page):
    data = extract(
        html_page,
        [{"name": "x", "selector": ".updated", "regex": r"不存在的(\d+)", "default": "NA"}],
    )
    assert data["x"] == "NA"


def test_html_all_returns_list(html_page):
    data = extract(html_page, [{"name": "names", "selector": ".quote .name", "all": True}])
    assert data["names"] == ["304/2B", "316L/2B", "2205"]


def test_html_all_regex_applied_per_item(html_page):
    data = extract(
        html_page,
        [
            {
                "name": "hrefs",
                "selector": "a.detail",
                "attr": "href",
                "all": True,
                "regex": r"/quote/(\w+)",
            }
        ],
    )
    assert data["hrefs"] == ["304", "316l", "2205"]


def test_html_all_missing_uses_default(html_page):
    data = extract(
        html_page,
        [{"name": "none", "selector": ".does-not-exist", "all": True, "default": ["fallback"]}],
    )
    assert data["none"] == ["fallback"]


def test_html_child_fields_return_list_of_dicts(html_page):
    rows = extract(
        html_page,
        [
            {
                "name": "quotes",
                "selector": "li.quote",
                "fields": [
                    {"name": "code", "attr": "data-code"},
                    {"name": "name", "selector": ".name"},
                    {"name": "price", "selector": ".price", "default": "-"},
                    {"name": "url", "selector": "a.detail", "attr": "href"},
                ],
            }
        ],
    )["quotes"]
    assert len(rows) == 3
    assert rows[0] == {"code": "304", "name": "304/2B", "price": "13,800", "url": "/quote/304"}
    # 空白价格被替换成默认值
    assert rows[2]["price"] == "-"


def test_html_missing_selector_uses_default(html_page):
    data = extract(html_page, [{"name": "gone", "selector": "div.gone", "default": "N/A"}])
    assert data["gone"] == "N/A"


# ────────────────────────────── JSON ──────────────────────────────


@pytest.mark.parametrize(
    ("data", "path", "expected"),
    [
        ({"a": {"b": [10, 20]}}, "a.b[1]", 20),
        ({"a": {"b": [{"n": "x"}, {"n": "y"}]}}, "a.b[*].n", ["x", "y"]),
        ({"a": {"b": [{"n": "x"}, {"n": "y"}]}}, "a.b.n", ["x", "y"]),
        ({"a": 1}, "a.missing", None),
        ({"a": 1}, "$.a", 1),
        ({"a": 1}, "$", {"a": 1}),
        ([1, 2, 3], "[1]", 2),
    ],
)
def test_json_path_get(data, path, expected):
    assert json_path_get(data, path) == expected


def test_json_extract_scalars(json_page):
    data = extract(
        json_page,
        [
            {"name": "date", "path": "data.date"},
            {"name": "total", "path": "data.total"},
            {"name": "first", "path": "data.items[0].name"},
            {"name": "trend", "path": "data.items[1].trend"},
        ],
    )
    assert data == {"date": "2026-12-20", "total": 2, "first": "304/2B", "trend": "down"}


def test_json_extract_list_and_child_fields(json_page):
    data = extract(
        json_page,
        [
            {"name": "names", "path": "data.items[*].name"},
            {
                "name": "items",
                "path": "data.items[*]",
                "fields": [
                    {"name": "name", "path": "name"},
                    {"name": "price", "path": "price"},
                ],
            },
        ],
    )
    assert data["names"] == ["304/2B", "316L/2B"]
    assert data["items"] == [
        {"name": "304/2B", "price": 13800},
        {"name": "316L/2B", "price": 24500},
    ]


def test_json_extract_missing_uses_default(json_page):
    data = extract(json_page, [{"name": "missing", "path": "data.nope", "default": "N/A"}])
    assert data["missing"] == "N/A"
