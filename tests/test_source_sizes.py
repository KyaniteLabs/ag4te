"""Tests for the repository's Python source-size guard."""

from pathlib import Path

from scripts.check_python_sizes import violations


def test_archaeology_sources_stay_within_size_limits():
    sources = sorted(Path("archaeology").rglob("*.py"))

    assert violations(sources) == []


def test_source_size_guard_accepts_small_source(tmp_path):
    source = tmp_path / "small.py"
    source.write_text("def small():\n    return 1\n", encoding="utf-8")

    assert violations([source]) == []


def test_source_size_guard_reports_long_function(tmp_path):
    source = tmp_path / "large_function.py"
    source.write_text("def large():\n" + "    pass\n" * 401, encoding="utf-8")

    result = violations([source])

    assert len(result) == 1
    assert "large has 402 lines" in result[0]


def test_source_size_guard_reports_large_module(tmp_path):
    source = tmp_path / "large_module.py"
    source.write_text("value = 1\n" * 1801, encoding="utf-8")

    result = violations([source])

    assert len(result) == 1
    assert "module has 1801 lines" in result[0]
