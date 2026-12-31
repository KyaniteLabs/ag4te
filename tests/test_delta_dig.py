import json
import os
import random
import subprocess
import time
from pathlib import Path

import pytest
from click.testing import CliRunner

from archaeology.cli import main

SUMMARY = "0 new commits, 0 new signals"
# Printed with the platform's own separators.
REPORT = f"Delta report: {Path('projects/history/data/latest.json')}"


def git(repo, *args, date="2025-01-01T12:00:00Z"):
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Fixture",
        "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_NAME": "Fixture",
        "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
        "GIT_AUTHOR_DATE": date,
        "GIT_COMMITTER_DATE": date,
    }
    return subprocess.check_output(["git", "-C", str(repo), *args], env=env, text=True).strip()


def big_history(folder, count=6000):
    """Write `count` commits, one merge in forty, through one fast-import stream."""
    who = "Fixture <fixture@example.invalid>"
    kinds = ("feat", "fix", "docs", "refactor", "test", "chore", "perf")
    scopes = ("cli", "db", "sessions", "viz", None, None)
    picks = random.Random(1)
    parts = ["reset refs/heads/main\n"]
    tips = []
    for i in range(count):
        merge = bool(i and tips) and i % 40 == 39
        if merge:
            subject = f"Merge branch 'topic-{i}'"
        else:
            kind, scope = picks.choice(kinds), picks.choice(scopes)
            subject = f"{kind}({scope}): change {i}" if scope else f"{kind}: change {i}"
        stamp = 1_600_000_000 + i * 10_800
        parts.append(
            f"commit refs/heads/main\nmark :{i + 1}\n"
            f"author {who} {stamp} +0000\ncommitter {who} {stamp} +0000\n"
            f"data {len(subject.encode())}\n{subject}\n"
        )
        if merge:
            parts.append(f"from :{i}\nmerge :{tips.pop(picks.randrange(len(tips)))}\n")
        elif i:
            parts.append(f"from :{i}\n")
        if i % 25 == 24:
            tips.append(i + 1)
            parts.append(f"reset refs/heads/topic-{i}\nfrom :{i + 1}\n")
    parts.append(f"reset HEAD\nfrom :{count}\ndone\n")
    folder.mkdir()
    git(folder, "init", "-q")
    subprocess.run(
        ["git", "-C", str(folder), "fast-import", "--quiet"],
        input="".join(parts).encode(),
        check=True,
    )


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "repo"
    folder.mkdir()
    git(folder, "init", "-q")
    git(folder, "commit", "--allow-empty", "-qm", "chore: seed history")
    return folder


def delta(repo, *options):
    return CliRunner().invoke(main, ["dig", str(repo), "--delta", "history", *options])


def test_delta_rolls_only_when_requested(repo):
    assert delta(repo).exit_code != 0
    assert delta(repo, "--roll").exit_code == 0
    git(
        repo,
        "commit",
        "--allow-empty",
        "-qm",
        "feat(cli)!: add reports",
        date="2025-02-01T12:00:00Z",
    )
    head = git(repo, "rev-parse", "HEAD")
    path = Path("projects/history/data/latest.json")
    for options in ((), (), ("--roll",)):
        result = delta(repo, *options)
        assert result.exit_code == 0, result.output
        report = json.loads(path.read_text(encoding="utf-8"))["delta"]
        assert report["new_commits"] == [
            {"hash": head, "kind": "feat", "scope": "cli", "subject": "feat(cli)!: add reports"}
        ]
        assert report["commit_counts"] == {"code": 1, "merge": 0}
        assert report["by_kind_and_scope"] == [{"kind": "feat", "scope": "cli", "count": 1}]
        assert report["features"] == ["feat(cli)!: add reports"]
        assert any(signal["type"] == "gap" for signal in report["new_signals"])
        assert report["era_boundaries_changed"] is True
    result = delta(repo, "--roll")
    assert result.exit_code == 0, result.output
    report = json.loads(path.read_text(encoding="utf-8"))["delta"]
    assert report["new_commits"] == report["new_signals"] == []
    assert report["era_boundaries_changed"] is False


def test_delta_on_a_large_repository_stays_under_a_minute(repo):
    large = repo.parent / "large"
    big_history(large)
    assert git(large, "rev-list", "--count", "--all") == "6000"

    started = time.monotonic()
    seeded = delta(large, "--roll")
    assert seeded.exit_code == 0, seeded.output
    assert time.monotonic() - started < 60
    assert seeded.stdout.splitlines() == [SUMMARY, REPORT]

    git(
        large,
        "commit",
        "--allow-empty",
        "-qm",
        "feat(db): add an index",
        date="2023-01-01T12:00:00Z",
    )
    started = time.monotonic()
    changed = delta(large, "--roll")
    assert changed.exit_code == 0, changed.output
    assert time.monotonic() - started < 60
    report = json.loads(Path("projects/history/data/latest.json").read_text(encoding="utf-8"))
    assert report["delta"]["commit_counts"] == {"code": 1, "merge": 0}
    assert report["delta"]["by_kind_and_scope"] == [{"kind": "feat", "scope": "db", "count": 1}]
    assert report["delta"]["features"] == ["feat(db): add an index"]
    assert len(report["baseline"]["commits"]) == 6001


def test_unreadable_baseline_names_the_file_and_keeps_it(repo):
    assert delta(repo, "--roll").exit_code == 0
    path = Path("projects/history/data/latest.json")
    path.write_text("{not json", encoding="utf-8")
    result = delta(repo, "--roll")
    assert result.exit_code != 0
    assert f"{path} is not valid JSON" in result.output
    assert path.read_text(encoding="utf-8") == "{not json"


def test_wrong_repository_keeps_previous_delta(repo):
    assert delta(repo, "--roll").exit_code == 0
    path = Path("projects/history/data/latest.json")
    saved = path.read_bytes()
    other = repo.parent / "other"
    git(repo, "clone", "-q", str(repo), str(other))
    result = delta(other, "--roll")
    assert result.exit_code != 0 and "another repository" in result.output
    assert path.read_bytes() == saved


def test_delta_can_start_from_an_existing_full_mine(repo):
    runner = CliRunner()
    assert runner.invoke(main, ["init", "history"]).exit_code == 0
    result = runner.invoke(main, ["mine", str(repo), "--project", "history"])
    assert result.exit_code == 0, result.output
    old_commits = Path("projects/history/data/github-commits.csv").read_bytes()
    git(repo, "commit", "--allow-empty", "-qm", "fix: new evidence", date="2025-01-02T12:00:00Z")
    result = delta(repo)
    assert result.exit_code == 0, result.output
    stored = json.loads(Path("projects/history/data/latest.json").read_text(encoding="utf-8"))
    assert stored["delta"]["commit_counts"] == {"code": 1, "merge": 0}
    assert Path("projects/history/data/github-commits.csv").read_bytes() == old_commits


def test_delta_rejects_shallow_history(repo):
    shallow = repo.parent / "shallow"
    git(repo, "clone", "-q", "--depth", "1", repo.as_uri(), str(shallow))
    result = delta(shallow, "--roll")
    assert result.exit_code != 0 and "Shallow history" in result.output
    assert not Path("projects/history/data/latest.json").exists()


def test_extract_sessions_since_filters_before_parsing(repo):
    runner = CliRunner()
    assert runner.invoke(main, ["init", "sessions"]).exit_code == 0
    folder = repo.parent / "-sessions"
    folder.mkdir()
    for name, mtime in [("older", 1_600_000_000), ("newer", 1_800_000_000)]:
        path = folder / f"{name}.jsonl"
        path.write_text("{}\n", encoding="utf-8")
        os.utime(path, (mtime, mtime))
    result = runner.invoke(
        main,
        [
            "extract-sessions",
            "sessions",
            "--sessions-dir=-sessions",
            "--since",
            "2025-01-01T00:00:00Z",
        ],
    )
    assert result.exit_code == 0, result.output
    text = Path("projects/sessions/data/raw-sessions.md").read_text(encoding="utf-8")
    assert "Extracted from 1 Claude Code session logs" in text


def test_extract_sessions_since_requires_an_offset(repo):
    runner = CliRunner()
    assert runner.invoke(main, ["init", "sessions"]).exit_code == 0
    result = runner.invoke(main, ["extract-sessions", "sessions", "--since", "2025-01-01"])
    assert result.exit_code != 0
    assert "expected an ISO 8601 timestamp with a UTC offset" in result.output
    assert not Path("projects/sessions/data/raw-sessions.md").exists()
