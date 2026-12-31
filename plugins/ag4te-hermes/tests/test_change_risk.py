"""Change risk in a dig: the soft-fail DevArch step, the four readings in dig.json, the
ag4te_blast_radius tool, and the /icon routes that serve the real artwork."""

import base64
import importlib.util
import inspect
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from test_summary import ag, git_repo

PKG = Path(__file__).resolve().parent.parent


def _bucket(commits, **rates):
    row = {
        "commits": commits,
        "n": commits,
        "rework_72h_commits": 0,
        "rework_72h_rate": None,
        "fix_72h_commits": 0,
        "fix_72h_rate": None,
        "median_change_size": None,
        "test_touch_commits": 0,
        "test_touch_ratio": None,
        "agent_assisted": None,
        "co_authored": None,
    }
    row.update(rates)
    return row


OWNER_ROW = {
    "subsystem": "(root)",
    "weight": 2.5,
    "bus_factor": 1,
    "top_owner": "Ada Lovelace",
    "top_share": 0.8,
    "days_since_touch": 3,
    "active_authors": 2,
    "authors": 2,
    "alerts": ["single-owner"],
    "owners": [{"name": "Ada Lovelace", "share": 0.8}, {"name": "Lin", "share": 0.2}],
}
READINGS = {
    "coupling": {
        "metric": "directional",
        "min_co_changes": 3,
        "min_coupling": 0.4,
        "files": 2,
        "pairs_total": 1,
        "pairs": [
            {
                "a": "a.py",
                "b": "tests/test_a.py",
                "co_changes": 3,
                "commits_a": 3,
                "commits_b": 4,
                "a_to_b": 1.0,
                "b_to_a": 0.75,
                "coupling": 1.0,
                "stronger": "a_to_b",
            }
        ],
    },
    "rework_risk": {
        "metric": "churn x fixes x rework",
        "window_days": 14,
        "sample_size": 3,
        "axes": {
            "lines_changed": [0, 40],
            "fix_density": [0.0, 1.0],
            "rework_14d_rate": [0.0, 1.0],
        },
        "files": [
            {
                "path": "a.py",
                "commits": 5,
                "lines_changed": 40,
                "fix_commits": 2,
                "fix_density": 0.4,
                "rework_14d_commits": 4,
                "rework_14d_rate": 0.8,
                "churn_norm": 1.0,
                "risk_score": 0.32,
                "role": "source",
            }
        ],
    },
    "contributor_quality": {
        "metric": "rework within 72h",
        "window_hours": 72,
        "identities": {"people": 2, "agents": 0, "bots": 0},
        "people": _bucket(
            3,
            rework_72h_commits=1,
            rework_72h_rate=0.3333,
            fix_72h_commits=1,
            fix_72h_rate=0.3333,
            median_change_size=6.0,
            test_touch_ratio=0.0,
            agent_assisted=0,
        ),
        "agents": _bucket(0, co_authored=0),
        "bots": _bucket(0),
        "named_agents": [],
        "generated_by": [],
    },
    "ownership_risk": {
        "metric": "90-day half-life",
        "half_life_days": 90.0,
        "stale_after_days": 90,
        "active_window_days": 365,
        "subsystems": 1,
        "repository": {**OWNER_ROW, "subsystem": "(repository)"},
        "alerts": {"single_owner": 1, "stale": 0},
        "rows": [OWNER_ROW],
    },
}


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, PKG / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def runner_recording(calls, readings=READINGS, fail=()):
    """A DevArch stand-in: records every call and answers hotspots with the readings."""

    def runner(args, settings):
        calls.append(list(args))
        if args[0] in fail:
            return {"ok": False, "err": "boom"}
        if args[0] == "hotspots":
            return {"ok": True, "out": json.dumps({"schema_version": 1, **readings})}
        return {"ok": True}

    return runner


def settings_for(root, tmp_path, **more):
    return {"repo_roots": str(root), "data_dir": str(tmp_path / "data"), "time_zone": "UTC", **more}


def wire_settings(monkeypatch, settings):
    """Let the tools, which read the bound services, see these settings instead."""
    monkeypatch.setattr(ag, "_services", SimpleNamespace(settings=settings))


# ------------------------------------------------------------------ the dig step


def test_the_dig_measures_change_risk_with_its_own_identities(tmp_path):
    root = tmp_path / "ws"
    git_repo(root / "Repo One")
    s = settings_for(root, tmp_path)
    calls = []
    repo = ag.resolve_repo(str(root / "Repo One"), s)
    st = ag.run_dig(repo, "repo-one", s, runner=runner_recording(calls))
    assert st["state"] == "done" and st["warnings"] == []
    assert st["completed"][-1] == "Mapping change risk"
    (hot,) = [c for c in calls if c[0] == "hotspots"]
    # DevArch takes the repository as --repo here too (tests/test_ag4te_devarch_contract.py
    # parses this vector with the real command line).
    assert hot[1:3] == ["--repo", str(repo)] and hot[3] == "--json"
    assert hot[4:6] == ["--history", "head"]
    ident = Path(hot[hot.index("--identity-map") + 1])
    assert ident.name == ag.IDS_FILE and ident.is_file()
    doc = json.loads(ident.read_text(encoding="utf-8"))
    # the two Ada spellings the dig merged are one person, named as the page names them
    assert doc["aliases"]["Ada"] == "Ada Lovelace" and doc["aliases"]["ada@x.io"] == "Ada Lovelace"
    assert doc["classes"]["ada@x.io"] == "human" and doc["classes"]["lin@x.io"] == "human"
    assert doc["agent_identities"] == [] and doc["bot_identities"] == []

    d = ag.load_dig("repo-one", s)
    for key in ag.CHANGE_RISK_KEYS:
        assert d[key] == READINGS[key], key
    assert d["people"] == {"human": 2, "agent": 0, "bot": 0}


def test_history_all_is_passed_to_the_change_risk_step(tmp_path):
    root = tmp_path / "ws"
    git_repo(root / "Repo One")
    s = settings_for(root, tmp_path, history="all")
    calls = []
    repo = ag.resolve_repo(str(root / "Repo One"), s)
    ag.run_dig(repo, "repo-one", s, runner=runner_recording(calls))
    (hot,) = [c for c in calls if c[0] == "hotspots"]
    assert hot[hot.index("--history") + 1] == "all"


def test_a_failed_change_risk_step_is_logged_not_warned_and_the_delta_still_rolls(tmp_path):
    root = tmp_path / "ws"
    git_repo(root / "Repo One")
    s = settings_for(root, tmp_path)
    calls = []
    repo = ag.resolve_repo(str(root / "Repo One"), s)
    failing = runner_recording(calls, fail=("hotspots",))
    ag.run_dig(repo, "repo-one", s, runner=failing, delta=True)
    st = ag.read_status("repo-one", s)
    assert st["state"] == "done" and st["warnings"] == []  # an enrichment never warns
    d = ag.load_dig("repo-one", s)
    assert d["delta"] == {"seeded": True}  # the baseline was recorded despite the miss
    assert not any(k in d for k in ag.CHANGE_RISK_KEYS)
    ag.run_dig(
        repo, "repo-one", s, runner=failing, delta=True
    )  # the next delta still reports and rolls
    d = ag.load_dig("repo-one", s)
    assert d["delta"]["commit_counts"] == {"code": 0, "merge": 0}
    assert not any(k in d for k in ag.CHANGE_RISK_KEYS)


def test_change_risk_that_is_not_json_is_logged_and_ignored(tmp_path, caplog):
    root = tmp_path / "ws"
    git_repo(root / "Repo One")
    s = settings_for(root, tmp_path)
    repo = ag.resolve_repo(str(root / "Repo One"), s)

    def runner(args, settings):
        return (
            {"ok": True, "out": "<html>maintenance</html>"}
            if args[0] == "hotspots"
            else {"ok": True}
        )

    st = ag.run_dig(repo, "repo-one", s, runner=runner)
    assert st["state"] == "done" and st["warnings"] == []
    assert not any(k in ag.load_dig("repo-one", s) for k in ag.CHANGE_RISK_KEYS)
    assert "change risk not measured" in caplog.text


def test_stored_readings_are_bounded_and_malformed_ones_are_dropped():
    long_text = "x" * 900
    row = {"path": long_text, "commits": 3, "risk_score": 0.5, "extra": None}
    doc = {
        "coupling": {
            "metric": "m",
            "pairs": [dict(READINGS["coupling"]["pairs"][0]) for _ in range(40)],
        },
        "rework_risk": {
            "metric": "m",
            "files": [row] * 30,
            "axes": {"lines_changed": [0, float("nan")]},
        },
        "contributor_quality": {
            "metric": "m",
            "generated_by": [{"name": long_text, "commits": 2}] * 9,
        },
        "ownership_risk": {"no_metric": True},  # not a reading the page can draw
        "commits": {"considered": 3},  # the engine's key for the commits the readings rest on
    }
    out = ag.change_risk_sections({"change_risk": doc})
    assert set(out) == {"coupling", "rework_risk", "contributor_quality", "change_risk"}
    assert out["change_risk"] == {
        "commits": {
            "considered": 3,
            "merges": None,
            "mega_commits_excluded": None,
            "max_commit_files": None,
            "noise_paths_excluded": None,
        },
        "as_of": None,
        "history": None,
        "identity_basis": None,
    }
    assert len(out["coupling"]["pairs"]) == 20
    assert len(out["rework_risk"]["files"]) == 10
    (stored,) = out["rework_risk"]["files"][:1]
    assert len(stored["path"]) == ag.CHANGE_RISK_STRINGS and stored["commits"] == 3
    assert out["rework_risk"]["axes"]["lines_changed"] == [0, None]  # NaN never reaches the page
    assert len(out["contributor_quality"]["generated_by"]) == 5
    assert len(out["contributor_quality"]["generated_by"][0]["name"]) == ag.CHANGE_RISK_STRINGS
    assert ag.change_risk_sections(None) == {} and ag.change_risk_sections({}) == {}
    assert ag.change_risk_sections({"change_risk": ["not", "a", "dict"]}) == {}


def test_digs_without_change_risk_still_load_and_read(tmp_path, monkeypatch):
    pdir = tmp_path / "data" / "projects" / "old"
    pdir.mkdir(parents=True)
    s = {"data_dir": str(tmp_path / "data")}
    wire_settings(monkeypatch, s)
    ag._write_json(pdir / ag.DIG_FILE, {"project": "old", "empty": True})
    d = ag.load_dig("old", s)
    assert not any(k in d for k in ag.CHANGE_RISK_KEYS)
    full = json.loads(ag.dig_tool({"project": "old", "detail": "full"}, chat=False))
    assert full["summary"] and not any(k in full for k in ag.CHANGE_RISK_KEYS)
    # once a dig carries the readings, the brief and the full detail carry them too
    fed = {
        "project": "old",
        "kinds": list(ag.KINDS),
        "kind_totals": [3, 0, 0, 0, 0, 0, 0],
        "commit_count": 3,
        "first": "2026-05-01",
        "last": "2026-05-03",
        "active_days": 2,
        "span_days": 3,
        "longest_streak": 2,
        "longest_gap": 0,
        "busiest_day": {"d": "2026-05-01", "n": 2},
        "clusters": [],
        "signals": [],
    }
    ag._write_json(pdir / ag.DIG_FILE, {**fed, **READINGS})
    brief = ag.brief(ag.load_dig("old", s))
    assert (
        "Change risk: 1 coupled pair, riskiest file a.py (score 0.32); bus factor 1, mostly Ada Lovelace."
        in brief
    )
    full = json.loads(ag.dig_tool({"project": "old", "detail": "full"}, chat=False))
    assert full["ownership_risk"]["repository"]["bus_factor"] == 1


def test_identity_map_needs_the_git_read(tmp_path):
    (tmp_path / "data").mkdir()
    assert ag.identity_map_file(tmp_path, {}) is None
    assert not (tmp_path / "data" / ag.IDS_FILE).exists()


# ------------------------------------------------------------------ the tool

BLAST = {
    "schema_version": 1,
    "metric": "directional",
    "thresholds": {"min_co_changes": 3, "min_coupling": 0.4, "max_commit_files": 50},
    "commits": {"considered": 3},
    "anchors": [
        {
            "pattern": "a.py",
            "path": "a.py",
            "commits": 2,
            "coupled": [
                {
                    "path": "tests/test_a.py",
                    "co_changes": 2,
                    "coupling": 1.0,
                    "reverse_coupling": 1.0,
                    "commits": 2,
                    "role": "test",
                }
            ],
            "companions": {"tests": ["tests/test_a.py"], "docs": []},
        }
    ],
    "top_pairs": [],
}


@pytest.fixture
def dug(tmp_path, monkeypatch):
    """A finished dig whose DevArch is a stand-in that answers blast-radius with BLAST."""
    root = tmp_path / "ws"
    git_repo(root / "Repo One")
    s = settings_for(root, tmp_path)
    repo = ag.resolve_repo(str(root / "Repo One"), s)
    calls = []
    ag.run_dig(repo, "repo-one", s, runner=runner_recording(calls))
    seen = []

    def fake_devarch(args, settings=None, cancel=None):
        seen.append(list(args))
        return {"ok": True, "out": json.dumps(BLAST)}

    monkeypatch.setattr(ag, "run_devarch", fake_devarch)
    wire_settings(monkeypatch, s)
    return SimpleNamespace(s=s, repo=repo, seen=seen, data=tmp_path / "data")


def test_blast_radius_tool_measures_paths_with_devarch_and_caps_the_reply(dug):
    out = json.loads(
        ag.blast_tool(
            {
                "project": "repo-one",
                "paths": ["a.py", "tests/*"],
                "min_co_changes": 2,
                "min_coupling": 0.6,
            },
            chat=False,
        )
    )
    (args,) = [c for c in dug.seen if c[0] == "blast-radius"]
    assert args[:3] == ["blast-radius", "--repo", str(dug.repo)]
    assert args[args.index("--min-co-changes") + 1] == "2"
    assert args[args.index("--min-coupling") + 1] == "0.6"
    assert args[args.index("--history") + 1] == "head"
    assert args[-3:] == ["--", "a.py", "tests/*"]  # paths after the separator, never as flags
    assert out["project"] == "repo-one" and out["source"] == "devarch"
    assert out["anchors"][0]["companions"] == {"tests": ["tests/test_a.py"], "docs": []}
    assert out["notice"] == ag.UNTRUSTED_NOTICE


def test_blast_radius_tool_defaults_its_thresholds_and_follows_history_all(dug, monkeypatch):
    monkeypatch.setitem(dug.s, "history", "all")
    ag.blast_tool({"project": "repo-one", "paths": ["a.py"]}, chat=False)
    (args,) = [c for c in dug.seen if c[0] == "blast-radius"]
    assert args[args.index("--min-co-changes") + 1] == "3"
    assert args[args.index("--min-coupling") + 1] == "0.4"
    assert args[args.index("--history") + 1] == "all"


def test_blast_radius_tool_without_paths_reads_the_dig(dug):
    out = json.loads(ag.blast_tool({"project": "repo-one"}, chat=False))
    assert out["source"] == "dig" and out["pairs"] == READINGS["coupling"]["pairs"]
    assert out["note"] is None and dug.seen == []  # nothing was run
    out = json.loads(ag.blast_tool({"project": "repo-one", "paths": []}, chat=False))
    assert out["pairs"] == READINGS["coupling"]["pairs"]
    ag._write_json(
        dug.data / "projects" / "repo-one" / ag.DIG_FILE, {"project": "repo-one", "empty": True}
    )
    out = json.loads(ag.blast_tool({"project": "repo-one"}, chat=False))
    assert out["pairs"] == [] and "dig the repository again" in out["note"]


def test_blast_radius_tool_refuses_bad_paths_and_numbers(dug):
    bad_paths = (
        ["../x"],
        ["a/../b"],
        ["-rf"],
        ["/etc/passwd"],
        ["a;rm -rf"],
        ["a\x00b"],
        [" a.py"],
        "a.py",
        ["a" * 201],
        list("abcdefghijklmn"),
    )
    for paths in bad_paths:
        out = json.loads(ag.blast_tool({"project": "repo-one", "paths": paths}, chat=False))
        assert "error" in out, paths
    bad_numbers = (
        {"min_co_changes": 0},
        {"min_coupling": 1.5},
        {"min_co_changes": True},
        {"min_coupling": "half"},
    )
    for args in bad_numbers:
        out = json.loads(
            ag.blast_tool({"project": "repo-one", "paths": ["a.py"], **args}, chat=False)
        )
        assert "error" in out, args
    assert "error" in json.loads(
        ag.blast_tool({"paths": ["a.py"]}, chat=False)
    )  # project is required
    assert "error" in json.loads(ag.blast_tool("nope", chat=False))
    assert dug.seen == []  # nothing reached DevArch


def test_blast_radius_tool_names_a_missing_dig_or_one_without_a_repository(dug, tmp_path):
    out = json.loads(ag.blast_tool({"project": "missing", "paths": ["a.py"]}, chat=False))
    assert out == {"error": "no finished dig named missing"}
    ag._write_json(dug.data / "projects" / "bare" / ag.DIG_FILE, {"project": "bare", "empty": True})
    out = json.loads(ag.blast_tool({"project": "bare", "paths": ["a.py"]}, chat=False))
    assert "does not record a repository" in out["error"]
    assert dug.seen == []


def test_blast_radius_tool_reads_only_under_repo_roots(dug, tmp_path):
    outside = git_repo(tmp_path / "elsewhere" / "Repo One")
    pdir = dug.data / "projects" / "repo-one"
    for name in (ag.META_FILE, ag.STATUS_FILE):
        pdir.joinpath(name).write_text(json.dumps({"repo": str(outside), "project": "repo-one"}))
    out = json.loads(ag.blast_tool({"project": "repo-one", "paths": ["a.py"]}, chat=False))
    assert "repo_roots" in out["error"] and dug.seen == []


def test_blast_radius_tool_keeps_dev_arch_failures_off_the_reply(dug, monkeypatch, caplog):
    monkeypatch.setattr(
        ag,
        "run_devarch",
        lambda *a, **k: {"ok": False, "err": "fatal: could not read /srv/atlas/private-repo"},
    )
    out = json.loads(ag.blast_tool({"project": "repo-one", "paths": ["a.py"]}, chat=False))
    assert out == {"error": "DevArch could not measure change coupling for this repository"}
    assert "/srv/atlas/private-repo" in caplog.text  # the operator still gets the cause
    monkeypatch.setattr(ag, "run_devarch", lambda *a, **k: {"ok": True, "out": "not json"})
    out = json.loads(ag.blast_tool({"project": "repo-one", "paths": ["a.py"]}, chat=False))
    assert "did not return JSON" in out["error"]


def test_the_runner_hands_back_a_whole_document(tmp_path, monkeypatch):
    """hotspots --json answers with more than 4000 characters; the runner must read it whole."""
    script = tmp_path / "devarch_stand_in.py"
    script.write_text(
        'import json\nprint(json.dumps({"coupling": {"metric": "m"}, "pad": "x" * 4500}))\n',
        encoding="utf-8",
    )
    settings = {"data_dir": str(tmp_path), "devarch_command": f'"{sys.executable}" "{script}"'}
    monkeypatch.setattr(ag, "_services", SimpleNamespace(settings=settings))
    res = ag.run_devarch(["hotspots", "--repo", str(tmp_path), "--json"])
    assert res["ok"] and len(res["out"]) > 4000
    measured = ag.measure_change_risk(tmp_path, tmp_path, ag.run_devarch, settings)
    assert measured["ok"] and measured["doc"]["pad"] == "x" * 4500


def test_blast_radius_tool_on_a_gateway_gives_counts_only(dug):
    out = json.loads(ag.blast_tool({"project": "repo-one", "paths": ["a.py"]}, chat=True))
    assert {k: v for k, v in out.items() if k != "notice"} == {
        "project": "repo-one",
        "count": 1,
        "note": "file names stay on the Desktop page",
    }
    assert out["notice"] == ag.UNTRUSTED_NOTICE and dug.seen == []


# ------------------------------------------------------------------ the icon


def test_icon_routes_serve_the_real_artwork():
    api = _load("ag4te_api_icon", "dashboard/plugin_api.py")
    shipped = (PKG / "icon.png").read_bytes()
    assert shipped[:8] == b"\x89PNG\r\n\x1a\n" and len(shipped) == 151044
    png = api.icon()
    assert png.media_type == "image/png" and png.body == shipped
    assert png.headers["cache-control"] == "private, max-age=3600"
    data = json.loads(api.icon_data_url().body)
    assert data["src"].startswith("data:image/png;base64,") and data["media_type"] == "image/png"
    assert base64.b64decode(data["src"].split(",", 1)[1]) == shipped
    assert api.ICON_FILE == (PKG / "icon.png").resolve()  # one fixed path beside the package


def test_icon_routes_answer_404_when_the_artwork_is_missing(tmp_path, monkeypatch):
    api = _load("ag4te_api_icon_missing", "dashboard/plugin_api.py")
    monkeypatch.setattr(api, "ICON_FILE", tmp_path / "gone.png")
    for route in (api.icon, api.icon_data_url):
        with pytest.raises(HTTPException) as exc:
            route()
        assert exc.value.status_code == 404 and "icon.png" in exc.value.detail


def test_icon_routes_are_read_only_and_take_no_request_input():
    api = _load("ag4te_api_icon_sig", "dashboard/plugin_api.py")
    routes = {r.path: sorted(r.methods) for r in api.router.routes if r.path.startswith("/icon")}
    assert routes == {"/icon": ["GET"], "/icon.json": ["GET"]}
    for route in (api.icon, api.icon_data_url):
        assert list(inspect.signature(route).parameters) == []  # no path, query or body to steer
