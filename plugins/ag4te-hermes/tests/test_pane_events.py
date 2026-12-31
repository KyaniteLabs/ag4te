"""Agent tools and dig progress notify Desktop without broadcasting private data."""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

PKG = Path(__file__).resolve().parents[1]


def load_plugin():
    spec = importlib.util.spec_from_file_location("ag4te_events_test", PKG / "core.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _emit_into(calls):
    def emit(event, payload=None):
        calls.append(("ag4te", event, payload))
        return True

    return emit


@pytest.fixture
def pane(tmp_path):
    """The plugin bound to services whose Desktop events are recorded in ``calls``."""
    calls = []
    ag = load_plugin()
    settings = {"data_dir": str(tmp_path)}
    ag.bind(SimpleNamespace(settings=settings, events=SimpleNamespace(emit=_emit_into(calls))))
    ag._write_json(tmp_path / "projects/demo" / ag.DIG_FILE, {"project": "demo", "empty": True})
    return ag, calls


def test_read_tools_select_and_refresh_the_pane(pane):
    ag, calls = pane
    summary = json.loads(ag.dig_tool({"project": "demo"}, chat=False))["summary"]
    assert (
        summary == f"{ag.UNTRUSTED_OPEN}\nNo commits found in that dig.\n{ag.UNTRUSTED_CLOSE}"
    )  # repo text stays marked
    assert calls == [("ag4te", "dig.selected", {"project": "demo"})]
    ag.dig_tool({}, chat=False)
    assert calls[-1] == ("ag4te", "projects.updated", {"count": 1})
    calls.clear()
    ag.dig_tool({"project": "missing"}, chat=False)
    ag.dig_tool({"project": "../private"}, chat=False)
    assert calls == []


@pytest.mark.parametrize("terminal", ["done", "failed", "cancelled"])
def test_status_events_whitelist_fields_after_persistence(pane, tmp_path, terminal):
    ag, calls = pane
    pdir = tmp_path / "projects/demo"
    ag._set_status(pdir, fresh=True, state="running", repo="/home/private/repo", label="secret")
    ag._set_status(pdir, state=terminal, warnings=["token=private"], error="private text")
    assert calls == [
        ("ag4te", "dig.updated", {"project": "demo", "state": "running"}),
        ("ag4te", "dig.updated", {"project": "demo", "state": terminal}),
    ]
    assert ag._read_json(pdir / ag.STATUS_FILE)["state"] == terminal
    with pytest.raises(ag.DigError):
        ag._set_status(pdir, state=terminal)
    assert len(calls) == 2


def test_slash_show_selects_and_status_keeps_json_with_setup_hint(pane):
    ag, calls = pane
    ag.slash("show demo", chat=False)
    assert calls == [("ag4te", "dig.selected", {"project": "demo"})]
    assert "Capabilities -> Plugins" in json.loads(ag.slash("status demo", chat=False))["desktop"]


@pytest.mark.parametrize(
    "view",
    [
        "overview",
        "story",
        "strata",
        "rhythm",
        "churn",
        "practices",
        "turning-points",
        "people",
        "change-size",
        "files",
        "releases",
        "commits",
    ],
)
def test_show_sections(pane, view):
    ag, calls = pane
    out = ag.show_tool({"view": view, "item_id": "abc123"})
    assert view in out and "open and enabled" in out
    assert calls == [("ag4te", "view.set", {"view": view, "item_id": "abc123"})]


@pytest.mark.parametrize(
    "args",
    [
        None,
        [],
        {},
        {"view": []},
        {"view": "unknown"},
        {"view": "x" * 1000},
        {"view": "story", "item_id": ""},
        {"view": "story", "item_id": "x" * 129},
        {"view": "story", "item_id": 1},
        {"view": "story", "item_id": "/home/private"},
        {"view": "story", "item_id": "x\n"},
        {"view": "story", "text": "private"},
    ],
)
def test_show_rejects_bad_input_without_events(pane, args):
    ag, calls = pane
    assert "error" in ag.show_tool(args).lower()
    assert calls == []


def test_show_without_item(pane):
    ag, calls = pane
    assert "story" in ag.show_tool({"view": "story"})
    assert calls == [("ag4te", "view.set", {"view": "story"})]


def test_a_copy_nobody_activated_tells_no_page(pane, tmp_path, monkeypatch):
    ag, calls = pane
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))  # its default workspace stays local
    offline = load_plugin()
    assert offline.services() is None
    assert "open and enabled" in offline.show_tool({"view": "story"})
    assert "Usage:" in offline.slash("", chat=False)
    assert calls == []


def test_event_delivery_failure_never_fails_the_dig_or_its_reply(pane, tmp_path):
    ag, calls = pane
    delivered = []

    def fail_delivery(event, payload=None):
        delivered.append((event, payload))
        raise RuntimeError("synthetic delivery failure")

    settings = {"data_dir": str(tmp_path)}
    ag.bind(SimpleNamespace(settings=settings, events=SimpleNamespace(emit=fail_delivery)))
    valid = tmp_path / "projects" / "demo"
    ag._set_status(valid, fresh=True, state="running")
    assert delivered == [("dig.updated", {"project": "demo", "state": "running"})]
    invalid = tmp_path / "projects" / "invalid name"
    result = ag._set_status(invalid, fresh=True, state="running")

    assert result["state"] == "running"
    assert ag._read_json(invalid / ag.STATUS_FILE)["state"] == "running"
    assert "summary" in json.loads(ag.dig_tool({"project": "demo"}, chat=False))
    assert calls == []  # the failing emitter replaced the recording one


def test_telling_the_page_imports_no_hermes(pane):
    ag, _ = pane
    before = set(sys.modules)

    ag._pane_event("projects.updated", {"count": 1})

    imported = {name.split(".")[0] for name in set(sys.modules) - before}
    assert not imported & {"hermes_cli", "hermes_sdk", "hermes_constants", "gateway", "tui_gateway"}


@pytest.mark.parametrize(
    "event,payload",
    [
        ("unknown", {}),
        ("view.set", {"view": "unknown"}),
        ("dig.selected", {"project": "demo", "repo": "/home/private"}),
        ("dig.updated", {"project": "demo", "state": "private text"}),
        ("projects.updated", {"count": -1}),
        ("projects.updated", {"count": True}),
    ],
)
def test_event_boundary_rejects_invalid_payloads(pane, event, payload):
    ag, calls = pane
    with pytest.raises(ag.DigError):
        ag._pane_event(event, payload)
    assert calls == []


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_desktop_events():
    result = subprocess.run(
        ["node", str(PKG / "tests/pane-events.test.cjs")],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
