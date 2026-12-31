"""What the AG4TE plugin hands DevArch parses with DevArch's own command line, and arrives whole.

The plugin (plugins/ag4te-hermes) runs DevArch as a subprocess, so its own tests answer with a
stand-in and never see click refuse an argument or a document come back cut short: 0.4.0 passed
``hotspots`` a positional repository where the command takes ``--repo``, and trimmed every
stdout to its last 4000 characters, less than ``hotspots --json`` answers for three commits.
Either alone lost all four change-risk readings on every real dig, with no warning (the step is
an enrichment, logged and skipped). This file has the real CLI. It builds the plugin's argument
vectors the way the dig and the blast-radius tool do, parses them with the commands themselves,
then runs both verbs for real through the plugin's own runner.
"""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import click
import pytest

from archaeology.cli import main

PLUGIN_CORE = Path(__file__).resolve().parents[1] / "plugins" / "ag4te-hermes" / "core.py"
GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Ada Lovelace",
    "GIT_AUTHOR_EMAIL": "ada@example.invalid",
    "GIT_COMMITTER_NAME": "Ada Lovelace",
    "GIT_COMMITTER_EMAIL": "ada@example.invalid",
}
# DevArch's command line, run by this interpreter: the package the tests import, no install needed.
REAL_DEVARCH = '"{}" -c "import sys; from archaeology.cli import main; sys.exit(main())"'.format(
    sys.executable
)


@pytest.fixture(scope="module")
def ag():
    spec = importlib.util.spec_from_file_location("ag4te_core_contract", PLUGIN_CORE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def dug(tmp_path, ag, monkeypatch):
    """A real repository, dug once through the plugin's pipeline with DevArch's commands recorded."""
    root = tmp_path / "ws"
    repo = root / "Contract Repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    history = [
        ("feat: add app", {"src/app.py": "1\n"}),
        ("feat: add test", {"src/app.py": "1\n2\n", "tests/test_app.py": "t\n"}),
        ("fix: guard empty input", {"src/app.py": "1\n3\n", "tests/test_app.py": "t\nu\n"}),
    ]
    for i, (subject, files) in enumerate(history):
        for path, text in files.items():
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            (repo / path).write_text(text, encoding="utf-8")
        git(repo, "add", "-A", date=f"2026-05-0{i + 1}T10:00:00+00:00")
        git(repo, "commit", "-q", "-m", subject, date=f"2026-05-0{i + 1}T10:00:00+00:00")
    settings = {"repo_roots": str(root), "data_dir": str(tmp_path / "data"), "time_zone": "UTC"}
    calls = []

    def recording(args, settings=None, cancel=None):
        calls.append([str(a) for a in args])
        return {"ok": True}

    monkeypatch.setattr(ag, "_services", SimpleNamespace(settings=settings))
    resolved = ag.resolve_repo(str(repo), settings)
    status = ag.run_dig(resolved, "contract", settings, runner=recording)
    assert status["state"] == "done", status
    return SimpleNamespace(repo=resolved, settings=settings, calls=calls)


def git(repo, *args, date=None):
    env = {**os.environ, **GIT_ENV}
    if date:
        env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    subprocess.run(["git", "-C", str(repo), *args], env=env, check=True, capture_output=True)


def parsed_by_cli(argv):
    """What ``devarch <argv>`` does before it runs: click's own parsing, refusals included.

    ``make_context`` is the call click's ``main()`` makes, so a refusal carries the text an
    operator reads, not click's internal parameter name.
    """
    command = main.commands[argv[0]]
    with command.make_context(f"devarch {argv[0]}", list(argv[1:])) as ctx:
        return ctx.params


def test_the_change_risk_step_hands_hotspots_a_vector_its_command_accepts(dug):
    (hot,) = [c for c in dug.calls if c[0] == "hotspots"]
    params = parsed_by_cli(hot)
    assert params["repo_path"] == str(dug.repo)
    assert params["as_json"] is True and params["history"] == "head"
    assert Path(params["identity_map"]).is_file()


def test_the_vector_0_4_0_shipped_is_refused():
    """The regression this file exists for: a positional repository is a usage error, not a reading."""
    with pytest.raises(click.ClickException) as refused:
        parsed_by_cli(["hotspots", "/somewhere/repo", "--json", "--history", "head"])
    # the text click shows once the command is known; str(exc) still carries the internal name
    assert refused.value.format_message() == "Missing option '--repo'."


def test_the_blast_radius_tool_hands_a_vector_its_command_accepts(dug, ag, monkeypatch):
    sent = []

    def stand_in(args, settings=None, cancel=None):
        sent.append([str(a) for a in args])
        return {"ok": True, "out": json.dumps({"anchors": []})}

    monkeypatch.setattr(ag, "run_devarch", stand_in)
    reply = json.loads(
        ag._blast_reply({"project": "contract", "paths": ["src/app.py", "tests/*"]}, chat=False)
    )
    assert reply["source"] == "devarch"
    (blast,) = sent
    params = parsed_by_cli(blast)
    assert params["repo_path"] == str(dug.repo) and params["as_json"] is True
    assert params["paths"] == ("src/app.py", "tests/*")  # after --, as paths
    assert (params["min_co_changes"], params["min_coupling"]) == (3, 0.4)


def test_both_verbs_run_for_real_through_the_plugins_runner(dug, ag, monkeypatch):
    """The step 0.4.0 lost: DevArch's own CLI, run the way the dig runs it, answers with the readings."""
    settings = {**dug.settings, "devarch_command": REAL_DEVARCH}
    monkeypatch.setattr(ag, "_services", SimpleNamespace(settings=settings))
    measured = ag.measure_change_risk(
        dug.repo, ag.project_dir("contract", settings), ag.run_devarch, settings
    )
    assert measured["ok"], measured
    assert set(measured["doc"]) >= set(ag.CHANGE_RISK_KEYS)
    assert measured["doc"]["commits"]["read"] == 3  # every commit, read from the real repository
    assert measured["doc"]["rework_risk"]["sample_size"] == 2  # src/app.py and its test
    # the document outlasts the tail a step summary needs, and the runner hands it back whole
    whole = ag.run_devarch([ag.HOTSPOTS_VERB, "--repo", str(dug.repo), "--json"], settings)
    assert whole["ok"] and len(whole["out"]) > 4000
    assert json.loads(whole["out"])["rework_risk"]["metric"]
    # and the blast tool reads the same repository the same way
    reply = json.loads(
        ag._blast_reply({"project": "contract", "paths": ["src/app.py"]}, chat=False)
    )
    assert reply["source"] == "devarch"
    assert reply["anchors"][0]["path"] == "src/app.py" and reply["anchors"][0]["commits"] == 3
