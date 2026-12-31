"""The hermes_sdk declaration in __init__.py, run offline on the real SDK.

Needs Hermes installed (``hermes_sdk.testing`` ships with Hermes Agent >= 1.1.0); skips elsewhere.
Tools and the command go through ``TestHost``, which applies the declared schemas exactly as
Hermes does, so a refused argument here is refused in Hermes too.
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip(
    "hermes_sdk.testing",
    reason="Hermes (hermes_sdk) is not installed; run under the Hermes runtime",
)

from hermes_sdk.commands import Skill, SlashCommand  # noqa: E402
from hermes_sdk.testing import FakeServices, FakeSession, TestHost  # noqa: E402

PKG = Path(__file__).resolve().parents[1]
LOCAL, CHAT = "cli", "telegram"


def _load(name="ag4te_sdk_surface"):
    """Import the plugin the way Hermes does: as a package, so its relative import resolves."""
    spec = importlib.util.spec_from_file_location(
        name, PKG / "__init__.py", submodule_search_locations=[str(PKG)]
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _services(tmp_path, surface=LOCAL, **settings):
    roots = tmp_path / "repos"
    roots.mkdir(exist_ok=True)
    return FakeServices(
        settings={"data_dir": str(tmp_path / "data"), "repo_roots": str(roots), **settings},
        surface=surface,
        profile_home=tmp_path / "profiles" / "work",
    )


def _tools(plugin):
    return {tool.name: tool for tool in plugin.tools}


def _dig(tmp_path, project="demo", repo=None):
    """A finished (empty) dig on disk; ``repo`` is the repository its status file records."""
    pdir = tmp_path / "data" / "projects" / project
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "dig.json").write_text(json.dumps({"project": project, "empty": True}), "utf-8")
    if repo is not None:  # a repository AG4TE may read: existing, with a .git, under the roots
        (repo / ".git").mkdir(parents=True, exist_ok=True)
        (pdir / "ag4te-status.json").write_text(json.dumps({"repo": str(repo)}), "utf-8")


def _described(node):
    """Whether a schema node (or a branch of its anyOf) carries a description."""
    if node.get("description"):
        return True
    return any(branch.get("description") for branch in node.get("anyOf", []))


# ---------------------------------------------------------------- declaration and schemas


def test_declares_the_command_three_tools_and_the_skill():
    mod = _load()
    plugin = mod.plugin
    assert [tool.name for tool in plugin.tools] == [
        "ag4te_dig",
        "ag4te_show",
        "ag4te_blast_radius",
    ]
    assert all(tool.toolset == "ag4te" and tool.emoji == "\U0001faa8" for tool in plugin.tools)
    assert all(tool.summary and "\n" not in tool.summary for tool in plugin.tools)
    command = [ext for ext in plugin.extensions if isinstance(ext, SlashCommand)]
    skill = [ext for ext in plugin.extensions if isinstance(ext, Skill)]
    assert [c.name for c in command] == ["ag4te"]
    assert command[0].description == "Dig a repository's history with AG4TE."
    assert command[0].args_hint == "list | show <project> | dig <repo> | stop | resume"
    assert [(s.name, s.path, s.description) for s in skill] == [
        (
            "ag4te",
            Path("skills/ag4te/SKILL.md"),
            "Read repository history and guide the AG4TE Desktop page.",
        )
    ]
    assert (PKG / "skills" / "ag4te" / "SKILL.md").is_file()
    assert plugin.declarations() == {
        "provides_tools": ["ag4te_blast_radius", "ag4te_dig", "ag4te_show"],
        "provides_hooks": [],
        "provides_middleware": [],
    }


def test_dig_schema_keeps_its_two_inputs_and_their_descriptions():
    tool = _tools(_load().plugin)["ag4te_dig"]
    params = tool.schema["parameters"]
    assert params["required"] == [] and params["additionalProperties"] is False
    assert set(params["properties"]) == {"project", "detail"}
    assert params["properties"]["project"]["default"] is None
    assert params["properties"]["detail"]["enum"] == ["brief", "full"]
    assert params["properties"]["detail"]["default"] == "brief"
    assert all(_described(p) for p in params["properties"].values())
    assert "project argument is required" in tool.description
    assert "epoch dig" in tool.description and "'epoch'" in tool.description
    assert "list" in tool.description.lower()  # listing without a project is still said
    assert "read-only" in tool.description.lower()


def test_show_schema_lists_the_views_and_constrains_the_item_id():
    mod = _load()
    params = _tools(mod.plugin)["ag4te_show"].schema["parameters"]
    assert params["required"] == ["view"] and params["additionalProperties"] is False
    assert params["properties"]["view"]["enum"] == list(mod.core.PANE_VIEWS)
    item = params["properties"]["item_id"]
    text = next(branch for branch in item["anyOf"] if branch.get("type") == "string")
    assert (text["minLength"], text["maxLength"]) == (1, 128)
    # Anchored: the schema is a search, the core's own check a fullmatch.
    assert text["pattern"] == f"^{mod.core.ITEM_ID_RE.pattern}$"
    assert item["default"] is None and _described(item)


def test_blast_radius_schema_is_read_only_and_requires_the_project():
    mod = _load()
    tool = _tools(mod.plugin)["ag4te_blast_radius"]
    params = tool.schema["parameters"]
    assert params["required"] == ["project"] and params["additionalProperties"] is False
    assert set(params["properties"]) == {"project", "paths", "min_co_changes", "min_coupling"}
    assert all(_described(p) for p in params["properties"].values())
    paths = next(b for b in params["properties"]["paths"]["anyOf"] if b.get("type") == "array")
    assert (paths["minItems"], paths["maxItems"]) == (1, mod.core.BLAST_MAX_PATHS)
    assert paths["items"] == {
        "type": "string",
        "minLength": 1,
        "maxLength": mod.core.BLAST_MAX_PATH_LEN,
    }
    assert params["properties"]["min_co_changes"]["default"] == 3
    assert params["properties"]["min_coupling"]["default"] == 0.4
    assert "read-only" in tool.description.lower() and "leave paths out" in tool.description


def test_every_schema_property_has_a_description():
    for tool in _load().plugin.tools:
        missing = [
            k for k, v in tool.schema["parameters"]["properties"].items() if not _described(v)
        ]
        assert not missing, f"{tool.name}: properties without a description: {missing}"


# ---------------------------------------------------------------- setup binds the services


def test_setup_binds_the_profile_services_and_cleanup_releases_them(tmp_path):
    mod = _load()
    svc = _services(tmp_path)
    assert mod.core.services() is None
    with TestHost(mod.plugin, services=svc, plugin_id="ag4te"):
        assert mod.core.services() is svc.to_services()
        assert mod.core._cfg("repo_roots") == str(tmp_path / "repos")
        assert mod.core._cfg("allow_dig_on_gateway") is False  # an unset setting is its default
        assert mod.core.workspace() == tmp_path / "data"
    assert mod.core.services() is None


def test_digs_stay_in_the_root_home_shared_by_every_profile(tmp_path, monkeypatch):
    """Earlier releases stored digs under the Hermes root, one folder for all profiles."""
    mod = _load()
    svc = FakeServices(settings={}, profile_home=tmp_path / "profiles" / "work")
    monkeypatch.delenv("HERMES_HOME", raising=False)
    with TestHost(mod.plugin, services=svc, plugin_id="ag4te"):
        assert mod.core._profile_root() == tmp_path
        assert mod.core.workspace() == tmp_path / "plugin-data" / "ag4te"


# ---------------------------------------------------------------- ag4te_dig


def test_dig_tool_lists_then_reads_a_dig_and_tells_the_page(tmp_path):
    mod = _load()
    svc = _services(tmp_path)
    with TestHost(mod.plugin, services=svc, plugin_id="ag4te") as host:
        assert json.loads(host.call_tool("ag4te_dig", {})) == {
            "digs": [],
            "notice": mod.core.UNTRUSTED_NOTICE,
        }
        assert svc.events.emitted == [("projects.updated", {"count": 0})]
        _dig(tmp_path, repo=None)
        out = json.loads(host.call_tool("ag4te_dig", {"project": "demo"}))
        assert out["summary"].startswith(mod.core.UNTRUSTED_OPEN)
        assert svc.events.emitted[-1] == ("dig.selected", {"project": "demo"})
        full = json.loads(host.call_tool("ag4te_dig", {"project": "demo", "detail": "full"}))
        assert {"summary", "eras", "signals", "manifest"} <= set(full)


def test_dig_tool_names_a_missing_dig_and_refuses_a_bad_project_name(tmp_path):
    mod = _load()
    svc = _services(tmp_path)
    _dig(tmp_path)
    with TestHost(mod.plugin, services=svc, plugin_id="ag4te") as host:
        assert json.loads(host.call_tool("ag4te_dig", {"project": "missing"})) == {
            "error": "no finished dig named missing"
        }
        out = json.loads(host.call_tool("ag4te_dig", {"project": "../private"}))
        assert "project names are" in out["error"]
        with pytest.raises(TypeError, match="detail"):
            host.call_tool("ag4te_dig", {"project": "demo", "detail": "everything"})
    assert svc.events.emitted == []  # nothing was selected, so nothing was told


def test_dig_tool_on_a_chat_platform_gives_counts_and_summaries_only(tmp_path):
    mod = _load()
    svc = _services(tmp_path, surface=CHAT)
    _dig(tmp_path, project="private-project-marker")
    with TestHost(mod.plugin, services=svc, plugin_id="ag4te") as host:
        assert json.loads(host.call_tool("ag4te_dig", {})) == {
            "count": 1,
            "states": {"none": 1},
            "notice": mod.core.UNTRUSTED_NOTICE,
        }
        full = json.loads(
            host.call_tool("ag4te_dig", {"project": "private-project-marker", "detail": "full"})
        )
        assert set(full) - {"notice"} == {"summary"}
        assert "private-project-marker" not in full["summary"]
        missing = json.loads(host.call_tool("ag4te_dig", {"project": "missing"}))
        assert missing == {"error": "no finished dig available"}  # not the name it asked for


# ---------------------------------------------------------------- ag4te_show


def test_show_tool_points_the_page_at_a_view(tmp_path):
    mod = _load()
    svc = _services(tmp_path)
    with TestHost(mod.plugin, services=svc, plugin_id="ag4te") as host:
        out = host.call_tool("ag4te_show", {"view": "story", "item_id": "era:3"})
        assert out == "Asked AG4TE to show story (item era:3); the page must be open and enabled."
        assert svc.events.emitted == [("view.set", {"view": "story", "item_id": "era:3"})]


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"view": "strata-v2"},
        {"view": "story", "item_id": ""},
        {"view": "story", "item_id": "x" * 129},
        {"view": "story", "item_id": "../etc"},
        {"view": "story", "item_id": 3},
        {"view": "story", "text": "private"},
    ],
)
def test_show_tool_refuses_bad_input_before_running(tmp_path, arguments):
    mod = _load()
    svc = _services(tmp_path)
    with TestHost(mod.plugin, services=svc, plugin_id="ag4te") as host:
        with pytest.raises(TypeError, match="invalid arguments"):
            host.call_tool("ag4te_show", arguments)
    assert svc.events.emitted == []


# ---------------------------------------------------------------- ag4te_blast_radius


def test_blast_radius_tool_reads_the_pairs_a_dig_stored(tmp_path):
    mod = _load()
    svc = _services(tmp_path)
    pdir = tmp_path / "data" / "projects" / "demo"
    pdir.mkdir(parents=True)
    pairs = [{"a": "src/app.py", "b": "tests/test_app.py", "co_changes": 4, "coupling": 0.5}]
    (pdir / "dig.json").write_text(
        json.dumps({"project": "demo", "coupling": {"pairs": pairs, "metric": "x"}}), "utf-8"
    )
    (tmp_path / "repos" / "r" / ".git").mkdir(parents=True)
    (pdir / "ag4te-status.json").write_text(  # the stored pairs belong to a repository
        json.dumps({"repo": str(tmp_path / "repos" / "r")}), "utf-8"
    )
    with TestHost(mod.plugin, services=svc, plugin_id="ag4te") as host:
        out = json.loads(host.call_tool("ag4te_blast_radius", {"project": "demo"}))
    assert out["source"] == "dig" and out["pairs"] == pairs and out["project"] == "demo"


def test_blast_radius_tool_refuses_traversal_flags_and_repositories_outside_the_roots(
    tmp_path, monkeypatch
):
    mod = _load()
    svc = _services(tmp_path)
    outside = tmp_path / "elsewhere" / "Repo One"
    (outside / ".git").mkdir(parents=True)
    _dig(tmp_path, repo=outside)
    ran = []
    monkeypatch.setattr(mod.core, "run_devarch", lambda *a, **k: ran.append(a))
    with TestHost(mod.plugin, services=svc, plugin_id="ag4te") as host:
        for paths in (
            ["../x"],
            ["a/../b"],
            ["-rf"],
            ["/etc/passwd"],
            ["a;rm -rf"],
            [" a.py"],
        ):
            out = json.loads(
                host.call_tool("ag4te_blast_radius", {"project": "demo", "paths": paths})
            )
            assert "error" in out, paths
        outside_reply = json.loads(
            host.call_tool("ag4te_blast_radius", {"project": "demo", "paths": ["a.py"]})
        )
        assert "repo_roots" in outside_reply["error"]
        for bad in (
            {"paths": []},
            {"paths": [""]},
            {"paths": ["x"] * 13},
            {"paths": ["x" * 201]},
            {"min_co_changes": 0},
            {"min_coupling": 1.5},
        ):
            with pytest.raises(TypeError, match="invalid arguments"):
                host.call_tool("ag4te_blast_radius", {"project": "demo", **bad})
        with pytest.raises(TypeError, match="project"):
            host.call_tool("ag4te_blast_radius", {"paths": ["a.py"]})
    assert ran == []  # nothing reached DevArch


def test_blast_radius_tool_names_a_missing_dig_and_stays_counts_on_a_chat(tmp_path):
    mod = _load()
    _dig(tmp_path, repo=tmp_path / "repos" / "r")
    with TestHost(mod.plugin, services=_services(tmp_path), plugin_id="ag4te") as host:
        out = json.loads(host.call_tool("ag4te_blast_radius", {"project": "missing"}))
        assert out == {"error": "no finished dig named missing"}
    with TestHost(
        mod.plugin, services=_services(tmp_path, surface=CHAT), plugin_id="ag4te"
    ) as host:
        out = json.loads(
            host.call_tool("ag4te_blast_radius", {"project": "demo", "paths": ["a.py"]})
        )
        assert {k: v for k, v in out.items() if k != "notice"} == {
            "project": "demo",
            "count": 0,
            "note": "file names stay on the Desktop page",
        }


# ---------------------------------------------------------------- /ag4te


def test_slash_command_on_the_local_host(tmp_path):
    mod = _load()
    _dig(tmp_path)
    with TestHost(mod.plugin, services=_services(tmp_path), plugin_id="ag4te") as host:
        assert host.run_command("ag4te", "") == mod.core.USAGE
        assert host.run_command("ag4te", "list") == "demo: none"
        assert (
            json.loads(host.run_command("ag4te", "status demo"))["desktop"]
            == mod.core.PANE_GUIDANCE
        )
        assert "project names are" in host.run_command("ag4te", "show ../etc")
        assert "repo_roots" in host.run_command("ag4te", f"dig {tmp_path}")  # exists, but outside
        assert host.run_command("ag4te", "unlock") == "No stale dig lease."


def test_slash_command_refuses_local_actions_on_a_chat_platform(tmp_path):
    mod = _load()
    _dig(tmp_path)
    with TestHost(
        mod.plugin, services=_services(tmp_path, surface=CHAT), plugin_id="ag4te"
    ) as host:
        assert "off on chat platforms" in host.run_command("ag4te", "dig ~/x")
        assert "off on chat platforms" in host.run_command("ag4te", "stop demo")
        assert "off on chat platforms" in host.run_command("ag4te", "resume demo")
        assert "only on the local Hermes host" in host.run_command("ag4te", "unlock")
        assert (
            host.run_command("ag4te", "list")
            == "1 dig: 1 none"  # a count, never the project's name
        )
        status = json.loads(host.run_command("ag4te", "status demo"))
        assert "desktop" in status and "state" in status
        assert set(status) <= {"state", "step", "steps", "interrupted", "cancelling", "desktop"}


def test_allow_dig_on_gateway_lets_a_chat_dig(tmp_path):
    mod = _load()
    with TestHost(
        mod.plugin,
        services=_services(tmp_path, surface=CHAT, allow_dig_on_gateway=True),
        plugin_id="ag4te",
    ) as host:
        assert host.run_command("ag4te", "dig /no/such/repo").endswith(
            "does not exist on the Hermes host"
        )


# ---------------------------------------------------------------- which callers count as chat


@pytest.mark.parametrize(
    "surface,platform,chat",
    [
        ("cli", "", False),
        ("tui", "", False),
        ("desktop", "", False),
        ("acp", "", False),
        (" CLI ", "", False),
        ("", "local", False),
        ("", "", True),
        ("telegram", "", True),
        ("discord", "", True),
        ("test", "", True),  # unknown
        ("", "gateway", True),
    ],
)
def test_only_known_local_surfaces_are_local(surface, platform, chat):
    mod = _load()
    svc = FakeServices(settings={}, session=FakeSession(surface=surface, platform=platform))
    with TestHost(mod.plugin, services=svc, plugin_id="ag4te") as host:
        if not chat:
            assert host.run_command("ag4te", "unlock") == "No stale dig lease."
        else:
            assert "only on the local Hermes host" in host.run_command("ag4te", "unlock")


def test_a_call_without_a_session_counts_as_chat():
    mod = _load()

    class NoSession:
        @property
        def session(self):
            raise RuntimeError("No session bound to this invocation")

    assert mod._on_chat(NoSession()) is True
