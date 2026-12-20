import pytest

from app.errors import ConfigError
from app.utils import atomic_write_text, chunk_text, now_in_tz, sha256_text


def test_chunk_text_short_returns_single_chunk():
    assert chunk_text("hello", 100) == ["hello"]


def test_chunk_text_respects_utf8_byte_limit():
    text = ("第一段内容很长" * 10 + "\n") * 5
    chunks = chunk_text(text, 120)
    assert len(chunks) > 1
    for chunk in chunks:
        assert len(chunk.encode("utf-8")) <= 120
    # 去掉换行后内容不丢
    assert "".join(chunks).replace("\n", "") == text.replace("\n", "")


def test_chunk_text_splits_single_long_line():
    text = "a" * 250
    chunks = chunk_text(text, 100)
    assert len(chunks) == 3
    assert "".join(chunks) == text
    assert all(len(c) <= 100 for c in chunks)


def test_chunk_text_cjk_single_char_boundary():
    text = "中" * 100  # 每个汉字 3 字节，共 300 字节
    chunks = chunk_text(text, 90)
    assert "".join(chunks) == text
    assert all(len(c.encode("utf-8")) <= 90 for c in chunks)


def test_sha256_stable():
    assert sha256_text("abc") == sha256_text("abc")
    assert len(sha256_text("abc")) == 64


def test_atomic_write_creates_dirs_and_overwrites(tmp_path):
    target = tmp_path / "a" / "b" / "file.txt"
    atomic_write_text(target, "第一版")
    assert target.read_text(encoding="utf-8") == "第一版"
    atomic_write_text(target, "第二版")
    assert target.read_text(encoding="utf-8") == "第二版"
    assert not (target.parent / "file.txt.tmp").exists()


def test_now_in_tz_invalid_raises():
    with pytest.raises(ConfigError):
        now_in_tz("Not/AZone")


def test_now_in_tz_returns_aware_datetime():
    now = now_in_tz("Asia/Shanghai")
    assert now.tzinfo is not None
    assert now.utcoffset().total_seconds() == 8 * 3600
