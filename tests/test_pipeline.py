import json
from pathlib import Path

import pytest
import yaml

import app.senders as senders_module
from app.config import load_config
from app.errors import SendError
from app.pipeline import run_job
from app.senders import clear_sender_cache
from app.senders.base import BaseSender

FIX = Path(__file__).parent / "fixtures"


class FailingSender(BaseSender):
    type_name = "failing"
    supports_file = False

    def send_text(self, to, text):
        raise SendError("模拟发送失败")


@pytest.fixture(autouse=True)
def _clear_cache():
    clear_sender_cache()
    yield
    clear_sender_cache()


def _make_config(tmp_path, *, options=None, sender_type="console", source_file="page.html"):
    (tmp_path / "templates").mkdir(exist_ok=True)
    (tmp_path / "templates" / "t.j2").write_text(
        "标题：{{ title }}\n更新时间：{{ updated }}", encoding="utf-8"
    )
    (tmp_path / "page.html").write_text(
        (FIX / "sample.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    base_options = {"skip_if_unchanged": True, "retry": 0, "retry_delay": 0}
    if options:
        base_options.update(options)
    cfg = {
        "timezone": "Asia/Shanghai",
        "state_file": "state/state.json",
        "log_dir": "logs",
        "senders": {"me": {"type": sender_type}},
        "jobs": [
            {
                "id": "demo",
                "source": {"type": "html", "file": source_file},
                "extract": {
                    "fields": [
                        {"name": "title", "selector": "h1.page-title"},
                        {"name": "updated", "selector": "p.updated"},
                    ]
                },
                "template": "templates/t.j2",
                "targets": [{"sender": "me", "to": "测试群"}],
                "options": base_options,
            }
        ],
    }
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    return load_config(path)


def test_dry_run_writes_preview_without_sending(tmp_path, capsys):
    config = _make_config(tmp_path)
    outcome = run_job(config, config.job("demo"), dry_run=True)
    assert outcome.status == "preview" and outcome.ok
    assert "不锈钢 304 冷轧报价" in outcome.rendered
    preview = tmp_path / "state" / "preview" / "demo.txt"
    assert preview.exists()
    assert "不锈钢 304 冷轧报价" in preview.read_text(encoding="utf-8")
    assert capsys.readouterr().out == ""  # 没有触发任何发送
    state = json.loads((tmp_path / "state" / "state.json").read_text(encoding="utf-8"))
    assert "last_hash" not in state["jobs"]["demo"]


def test_send_then_skip_when_content_unchanged(tmp_path, capsys):
    config = _make_config(tmp_path)
    job = config.job("demo")

    first = run_job(config, job)
    assert first.status == "success"
    assert first.deliveries == ["console→测试群"]
    sent_output = capsys.readouterr().out
    assert "标题：不锈钢 304 冷轧报价" in sent_output
    assert "更新时间：更新时间：2026-12-20 08:00:00" in sent_output

    second = run_job(config, job)
    assert second.status == "skipped"
    assert capsys.readouterr().out == ""  # 未重复发送

    state = json.loads((tmp_path / "state" / "state.json").read_text(encoding="utf-8"))
    assert state["jobs"]["demo"]["last_status"] == "success"
    assert len(state["jobs"]["demo"]["last_hash"]) == 64


def test_force_resends_even_if_unchanged(tmp_path, capsys):
    config = _make_config(tmp_path)
    job = config.job("demo")
    run_job(config, job)
    capsys.readouterr()
    forced = run_job(config, job, force=True)
    assert forced.status == "success"
    assert "标题：不锈钢 304 冷轧报价" in capsys.readouterr().out


def test_changed_content_triggers_resend(tmp_path, capsys):
    config = _make_config(tmp_path)
    job = config.job("demo")
    run_job(config, job)
    capsys.readouterr()

    page = tmp_path / "page.html"
    page.write_text(
        page.read_text(encoding="utf-8").replace("不锈钢 304 冷轧报价", "不锈钢 304 冷轧报价（更新）"),
        encoding="utf-8",
    )
    again = run_job(config, job)
    assert again.status == "success"
    assert "（更新）" in capsys.readouterr().out


def test_required_fields_missing_fails_without_sending(tmp_path, capsys):
    config = _make_config(tmp_path, options={"required_fields": ["title", "not_there"]})
    outcome = run_job(config, config.job("demo"))
    assert outcome.status == "failed"
    assert "not_there" in outcome.detail
    assert capsys.readouterr().out == ""
    state = json.loads((tmp_path / "state" / "state.json").read_text(encoding="utf-8"))
    assert state["jobs"]["demo"]["last_status"] == "failed"


def test_send_failure_marks_failed_and_notifies(tmp_path, capsys, monkeypatch):
    monkeypatch.setitem(senders_module.SENDER_TYPES, "failing", FailingSender)
    config = _make_config(
        tmp_path,
        sender_type="failing",
        options={"fail_notify": {"sender": "me", "to": "管理员"}},
    )
    # 失败通知也走 failing 通道，会抛 SendError，但不应影响主流程结果
    outcome = run_job(config, config.job("demo"))
    assert outcome.status == "failed"
    assert "模拟发送失败" in outcome.detail
    state = json.loads((tmp_path / "state" / "state.json").read_text(encoding="utf-8"))
    assert state["jobs"]["demo"]["last_status"] == "failed"


def test_fetch_failure_is_recorded_without_raising(tmp_path):
    config = _make_config(tmp_path, source_file="missing.html", options={"retry": 1, "retry_delay": 0})
    outcome = run_job(config, config.job("demo"))
    assert outcome.status == "failed"
    assert "抓取失败" in outcome.detail


def test_disabled_job_is_skipped_unless_forced(tmp_path):
    config = _make_config(tmp_path)
    config.job("demo").enabled = False
    outcome = run_job(config, config.job("demo"))
    assert outcome.status == "skipped"
    assert run_job(config, config.job("demo"), force=True).status == "success"


def test_sender_filter_limits_targets(tmp_path):
    config = _make_config(tmp_path)
    outcome = run_job(config, config.job("demo"), sender_names=["other"])
    assert outcome.status == "failed"
    assert "没有匹配的 targets" in outcome.detail
