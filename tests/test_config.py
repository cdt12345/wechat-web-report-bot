from pathlib import Path

import pytest
import yaml

from app.config import expand_env, load_config
from app.errors import ConfigError

ROOT = Path(__file__).resolve().parent.parent


def _write_config(tmp_path: Path, mutate=None) -> Path:
    cfg = {
        "senders": {"me": {"type": "console"}},
        "jobs": [
            {
                "id": "demo",
                "source": {"type": "html", "url": "https://example.com/"},
                "extract": {"fields": [{"name": "title", "selector": "h1"}]},
                "template": "t.j2",
                "targets": [{"sender": "me", "to": "文件传输助手"}],
            }
        ],
    }
    (tmp_path / "t.j2").write_text("{{ title }}", encoding="utf-8")
    if mutate:
        mutate(cfg)
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    return path


def test_example_config_is_valid():
    config = load_config(ROOT / "config.example.yaml")
    ids = [job.id for job in config.jobs]
    assert ids == ["daily_demo", "github_repo_watch"]
    for job in config.jobs:
        assert job.template.exists()
    assert config.jobs[0].enabled is True
    assert config.jobs[1].enabled is False


def test_expand_env_supports_default(monkeypatch):
    monkeypatch.setenv("MY_TOKEN", "abc123")
    result = expand_env({"a": "${MY_TOKEN}", "b": "${NOT_SET_XYZ:-fallback}", "c": 1})
    assert result == {"a": "abc123", "b": "fallback", "c": 1}


def test_expand_env_missing_without_default_raises(monkeypatch):
    monkeypatch.delenv("NOT_SET_XYZ", raising=False)
    with pytest.raises(ConfigError, match="NOT_SET_XYZ"):
        expand_env({"a": "${NOT_SET_XYZ}"})


def test_load_minimal_config(tmp_path):
    config = load_config(_write_config(tmp_path))
    job = config.job("demo")
    assert job.send_as == "text"
    assert job.targets == [{"sender": "me", "to": "文件传输助手"}]
    assert config.state_file == (tmp_path / "state" / "state.json")


def test_duplicate_job_id_rejected(tmp_path):
    def mutate(cfg):
        cfg["jobs"].append(dict(cfg["jobs"][0]))

    with pytest.raises(ConfigError, match="重复"):
        load_config(_write_config(tmp_path, mutate))


def test_unknown_sender_in_targets_rejected(tmp_path):
    def mutate(cfg):
        cfg["jobs"][0]["targets"].append({"sender": "nobody", "to": "x"})

    with pytest.raises(ConfigError, match="nobody"):
        load_config(_write_config(tmp_path, mutate))


def test_missing_template_rejected(tmp_path):
    def mutate(cfg):
        cfg["jobs"][0]["template"] = "missing.j2"

    with pytest.raises(ConfigError, match="模板文件不存在"):
        load_config(_write_config(tmp_path, mutate))


def test_image_mode_requires_image_template(tmp_path):
    def mutate(cfg):
        cfg["jobs"][0]["send_as"] = "image"

    with pytest.raises(ConfigError, match="image_template"):
        load_config(_write_config(tmp_path, mutate))


def test_field_without_selector_or_path_rejected(tmp_path):
    def mutate(cfg):
        cfg["jobs"][0]["extract"]["fields"].append({"name": "bad"})

    with pytest.raises(ConfigError, match="selector"):
        load_config(_write_config(tmp_path, mutate))


def test_nested_child_field_may_omit_selector(tmp_path):
    def mutate(cfg):
        cfg["jobs"][0]["extract"]["fields"].append(
            {
                "name": "rows",
                "selector": "li",
                "fields": [{"name": "code", "attr": "data-code"}],
            }
        )

    config = load_config(_write_config(tmp_path, mutate))
    assert config.job("demo").fields[-1]["fields"][0] == {"name": "code", "attr": "data-code"}


def test_missing_config_file_gives_friendly_error(tmp_path):
    with pytest.raises(ConfigError, match="找不到配置文件"):
        load_config(tmp_path / "nope.yaml")
