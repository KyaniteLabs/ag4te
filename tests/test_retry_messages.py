"""Regression tests for actionable retries on user-facing ValueErrors."""

import pytest

from archaeology.analysis_runner import AnalysisRunner
from archaeology.report import export_report
from archaeology.visualization.history import render_history


def test_visualization_error_includes_full_retry_commands(tmp_path):
    with pytest.raises(ValueError, match="devarch build-db demo && devarch visualize demo"):
        render_history(tmp_path / "demo")


def test_report_format_error_includes_retry_command(tmp_path):
    with pytest.raises(ValueError, match="devarch export-report demo --format markdown"):
        export_report("demo", tmp_path, fmt="pdf")


def test_retry_message_appends_concrete_invocation():
    from archaeology.errors import retry_message

    assert retry_message("bad input", "devarch analyze demo") == (
        "bad input; retry with `devarch analyze demo`"
    )


def test_analysis_retry_invocation_quotes_untrusted_project_name(tmp_path):
    runner = AnalysisRunner("demo; touch /tmp/unintended", str(tmp_path))

    with pytest.raises(ValueError) as error:
        runner.run_all(["not-a-vector"])

    assert "devarch analyze 'demo; touch /tmp/unintended' --help" in str(error.value)
