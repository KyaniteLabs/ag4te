"""AG4TE REST API, mounted by Hermes at /api/plugins/ag4te/."""

from __future__ import annotations

import base64
import importlib.util
import logging
import re
import sys
import threading
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import JSONResponse, Response

router = APIRouter()
logger = logging.getLogger(__name__)


_load_lock = threading.Lock()
_module_scan_size = -1
_registered_plugin = None
_fallback_plugin = None


def _manifest_name(default: str = "ag4te") -> str:
    """The plugin id from plugin.yaml (the key Hermes keeps settings under), not a literal."""
    try:
        text = (Path(__file__).resolve().parent.parent / "plugin.yaml").read_text(encoding="utf-8")
    except OSError:
        return default
    m = re.search(r"^name:\s*['\"]?([A-Za-z0-9_.-]+)['\"]?\s*$", text, re.M)
    return m.group(1) if m else default


PLUGIN_ID = _manifest_name()
_PRIVATE = "_ag4te_private"
# The plugin's real artwork, one fixed file beside the package; no request text reaches a path.
ICON_FILE = Path(__file__).resolve().parent.parent / "icon.png"
ICON_HEADERS = {"Cache-Control": "private, max-age=3600"}  # behind the gateway's auth


class _OfflineServices:
    """Stand-in for the hermes_sdk services when Hermes did not activate this copy of AG4TE.

    core reads three things off its bound services: ``settings.get``, ``profile_home`` and
    ``events.emit``. Here ``settings`` is the user's saved plugin settings
    (plugins.entries.ag4te.settings in the Hermes config), so a private copy honours the same
    repo_roots and timeouts as the activated plugin. The other two are never read: the workspace
    falls back to HERMES_HOME, and there is no page to tell.
    """

    def __init__(self, settings: dict | None = None) -> None:
        self.settings: dict = settings or {}


def _unreadable(exc: BaseException) -> HTTPException:
    # The cause can hold a home path, so it goes to the log, not to the HTTP client.
    logger.warning("AG4TE cannot read its settings from Hermes: %s", exc)
    return HTTPException(
        status_code=503,
        detail="AG4TE cannot read its settings from Hermes; not using defaults. See the Hermes log.",
    )


def _read_host_settings() -> dict:
    """The user's saved settings, {} outside Hermes; 503 when Hermes is here but unreadable."""
    try:
        from hermes_cli.config import load_config_readonly  # type: ignore
    except ModuleNotFoundError as exc:
        if exc.name == "hermes_cli" or sys.modules.get("hermes_cli", 0) is None:
            return {}  # no Hermes host (tests, standalone): the plugin defaults stand
        raise _unreadable(exc) from exc
    except ImportError as exc:  # Hermes is here but its loader is not: never fall back silently
        raise _unreadable(exc) from exc
    try:
        entry = ((load_config_readonly() or {}).get("plugins") or {}).get("entries", {}).get(
            PLUGIN_ID
        ) or {}
        return dict(entry.get("settings") or {})
    except Exception as exc:  # noqa: BLE001
        raise _unreadable(exc) from exc


def _plugin():
    # Prefer the copy Hermes activated (its __init__.py bound this profile's hermes_sdk services
    # into core, so it answers with the user's live settings). Hermes gives secondary profiles a
    # __home_<digest> module suffix, so find it by this plugin's core.py, not by name. Failing
    # that, one private copy is loaded under a lock and fed the saved settings on every call; the
    # running-dig registry is process-wide (see core._job_registry), so a second copy sees the same
    # digs. The result is cached until sys.modules changes size.
    global _module_scan_size, _registered_plugin, _fallback_plugin
    registered = _registered_plugin
    if registered is not None and sys.modules.get(registered.__name__) is registered:
        return registered
    fallback = _fallback_plugin
    if (
        fallback is not None
        and sys.modules.get(fallback.__name__) is fallback
        and len(sys.modules) == _module_scan_size
    ):
        return _with_settings(fallback)

    target = (Path(__file__).resolve().parent.parent / "core.py").resolve()
    registered = fallback = None
    private = None
    for name, mod in tuple(sys.modules.items()):
        if name == _PRIVATE:
            private = mod
            continue
        filename = getattr(mod, "__file__", None)
        if not filename or not hasattr(mod, "start_dig") or not hasattr(mod, "services"):
            continue
        try:
            if Path(filename).resolve() != target:
                continue
        except OSError:
            continue
        bound = mod.services()
        # An _OfflineServices is our own stand-in, not the services Hermes bound.
        if bound is not None and not isinstance(bound, _OfflineServices):
            registered = mod
            break
        fallback = fallback or mod
    if registered is not None:
        _registered_plugin = registered
        _fallback_plugin = registered
        _module_scan_size = len(sys.modules)
        return registered
    fallback = fallback or private
    if fallback is None or not hasattr(fallback, "start_dig"):
        with _load_lock:
            mod = sys.modules.get(_PRIVATE)
            fallback = mod if mod is not None and hasattr(mod, "start_dig") else _load_private()
    _fallback_plugin = fallback
    _module_scan_size = len(sys.modules)
    return _with_settings(fallback)


def _with_settings(mod):
    """Give a copy Hermes did not activate the user's saved settings."""
    bound = mod.services()
    if isinstance(bound, _OfflineServices):
        bound.settings = _read_host_settings()
        return mod
    if bound is None:
        mod.bind(_OfflineServices(_read_host_settings()))
    return mod


def _load_private():
    # core.py, not __init__.py: the domain logic needs no Hermes, and the declarations in
    # __init__.py only matter to the copy Hermes activates.
    pkg_dir = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location(_PRIVATE, pkg_dir / "core.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[_PRIVATE] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop(_PRIVATE, None)
        raise
    return mod


def _bad(exc: Exception, code: int = 400):
    raise HTTPException(status_code=code, detail=str(exc))


@router.get("/projects")
def projects():
    return {"projects": _plugin().list_projects()}


@router.get("/repos")
def repos():
    p = _plugin()
    return {"roots": [str(r) for r in p.repo_roots()], "repos": p.candidate_repos()}


@router.get("/dig")
def dig(project: str = Query(...)):
    p = _plugin()
    try:
        d = p.load_dig(p.validate_project(project))
    except p.DigError as exc:
        _bad(exc)
    if d is None:
        raise HTTPException(status_code=404, detail=f"no finished dig named {project}")
    return d


@router.get("/status")
def status(project: str = Query(...)):
    p = _plugin()
    try:
        return p.read_status(p.validate_project(project))
    except p.DigError as exc:
        _bad(exc)


@router.post("/dig")
def start(body: dict = Body(...)):
    p = _plugin()
    repo, project = body.get("repo"), body.get("project") or None
    try:
        return p.start_dig(
            repo, project, resume=bool(body.get("resume")), delta=body.get("delta") is True
        )
    except p.DigError as exc:
        _bad(exc, 409 if isinstance(exc, p.DigBusyError) else 400)


@router.post("/cancel")
def cancel(body: dict = Body(...)):
    p = _plugin()
    try:
        project = p.validate_project(body.get("project") or "")
    except p.DigError as exc:
        _bad(exc)
    try:
        return p.cancel_dig(project)
    except p.DigError as exc:
        _bad(exc, 409)


def _icon_bytes() -> bytes:
    """The shipped icon.png, or a 404 naming the file when it is gone."""
    try:
        return ICON_FILE.read_bytes()
    except OSError:
        raise HTTPException(status_code=404, detail="icon.png is missing from the plugin")


@router.get("/icon")
def icon() -> Response:
    """The plugin's artwork as PNG, from one fixed path; nothing under the request is read."""
    return Response(_icon_bytes(), media_type="image/png", headers=ICON_HEADERS)


@router.get("/icon.json")
def icon_data_url() -> JSONResponse:
    """The same image as a data URL.

    Desktop's ``ctx.rest`` carries JSON only: its bridge presents the gateway's credentials as
    headers, which a bare ``<img src>`` cannot send, and parses every reply as JSON. The page
    loads its brand mark through here, so one file serves both doors.
    """
    data = base64.b64encode(_icon_bytes()).decode("ascii")
    return JSONResponse(
        {"src": f"data:image/png;base64,{data}", "media_type": "image/png"}, headers=ICON_HEADERS
    )
