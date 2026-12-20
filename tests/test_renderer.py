from datetime import datetime

import pytest

from app.errors import RenderError
from app.renderer import build_context, make_meta, render_text


def _meta(now: datetime | None = None):
    return make_meta("job1", "https://example.com", now or datetime(2026, 12, 20, 8, 5))


def test_make_meta_fields():
    meta = _meta()
    assert meta["job_id"] == "job1"
    assert meta["date"] == "2026-12-20"
    assert meta["time"] == "08:05"
    assert meta["weekday"] == "星期日"


def test_render_text_with_loop_and_meta(tmp_path):
    tpl = tmp_path / "report.j2"
    tpl.write_text(
        "标题：{{ title }}\n"
        "{% for r in rows %}- {{ r.name }}: {{ r.price }}\n{% endfor %}"
        "日期：{{ meta.date }} {{ meta.weekday }}\n",
        encoding="utf-8",
    )
    ctx = build_context(
        {"title": "日报", "rows": [{"name": "304", "price": 13800}, {"name": "316L", "price": 24500}]},
        _meta(),
    )
    text = render_text(tpl, ctx)
    assert text == "标题：日报\n- 304: 13800\n- 316L: 24500\n日期：2026-12-20 星期日"


def test_render_text_data_namespace(tmp_path):
    tpl = tmp_path / "t.j2"
    tpl.write_text("{{ title }}|{{ data.title }}", encoding="utf-8")
    text = render_text(tpl, build_context({"title": "x"}, _meta()))
    assert text == "x|x"


def test_render_text_unknown_variable_raises(tmp_path):
    tpl = tmp_path / "bad.j2"
    tpl.write_text("{{ nope }}", encoding="utf-8")
    with pytest.raises(RenderError, match="nope"):
        render_text(tpl, build_context({}, _meta()))


def test_render_text_empty_result_raises(tmp_path):
    tpl = tmp_path / "empty.j2"
    tpl.write_text("   \n\n", encoding="utf-8")
    with pytest.raises(RenderError):
        render_text(tpl, build_context({}, _meta()))


def test_dt_filter(tmp_path):
    tpl = tmp_path / "t.j2"
    tpl.write_text("{{ t | dt('%Y/%m/%d') }}", encoding="utf-8")
    ctx = build_context({"t": datetime(2026, 12, 20, 8, 5)}, _meta())
    assert render_text(tpl, ctx) == "2026/12/20"
