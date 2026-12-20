from pathlib import Path

import yaml

from app.cli import main

FIX = Path(__file__).parent / "fixtures"


def _make_config(tmp_path) -> Path:
    (tmp_path / "templates").mkdir(exist_ok=True)
    (tmp_path / "templates" / "t.j2").write_text("标题：{{ title }}", encoding="utf-8")
    (tmp_path / "page.html").write_text(
        (FIX / "sample.html").read_text(encoding="utf-8"), encoding="utf-8"
    )
    cfg = {
        "timezone": "Asia/Shanghai",
        "state_file": "state/state.json",
        "log_dir": "logs",
        "senders": {"me": {"type": "console"}},
        "jobs": [
            {
                "id": "demo",
                "source": {"type": "html", "file": "page.html"},
                "extract": {"fields": [{"name": "title", "selector": "h1.page-title"}]},
                "template": "templates/t.j2",
                "targets": [{"sender": "me", "to": "测试群"}],
                "options": {"retry": 0},
            }
        ],
    }
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    return path


def test_check_command(tmp_path, capsys):
    config = _make_config(tmp_path)
    assert main(["check", "--config", str(config)]) == 0
    out = capsys.readouterr().out
    assert "配置 OK" in out
    assert "demo" in out
    assert "me（type=console）" in out


def test_run_dry_run_command(tmp_path, capsys):
    config = _make_config(tmp_path)
    assert main(["run", "--config", str(config), "--job", "demo", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "[预览] demo" in out
    assert "标题：不锈钢 304 冷轧报价" in out


def test_run_send_command(tmp_path, capsys):
    config = _make_config(tmp_path)
    assert main(["run", "--config", str(config), "--job", "demo"]) == 0
    out = capsys.readouterr().out
    assert "[成功] demo" in out
    assert "console→测试群" in out


def test_test_send_command(tmp_path, capsys):
    config = _make_config(tmp_path)
    code = main(
        ["test-send", "--config", str(config), "--sender", "me", "--to", "文件传输助手", "--text", "联调消息"]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "联调消息" in out
    assert "发送成功" in out


def test_missing_config_returns_nonzero(tmp_path, capsys):
    assert main(["check", "--config", str(tmp_path / "missing.yaml")]) == 1
    assert "找不到配置文件" in capsys.readouterr().err


def test_init_copies_example(tmp_path, capsys):
    target = tmp_path / "config.yaml"
    assert main(["init", "--config", str(target)]) == 0
    assert target.exists()
    assert (tmp_path / "state").is_dir()
    assert (tmp_path / "logs").is_dir()
    capsys.readouterr()
    # 再次执行不会覆盖
    assert main(["init", "--config", str(target)]) == 0
    assert "已存在" in capsys.readouterr().out
