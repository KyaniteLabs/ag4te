"""AG4TE for Hermes: dig a git repository's history and read its strata.

AG4TE is the Hermes face of DevArch (repo KyaniteLabs/ag4te). A *dig* reads one local repository's
history with ``git log`` (identities, author time with its offset, merge parents,
co-author trailers, per-file line counts, tags) and runs the DevArch pipeline (init, mine,
build-db, signals) into a private workspace under ``<HERMES_HOME>/plugin-data/ag4te/``. It
then folds both into one ``dig.json`` (schema 2, with a manifest: HEAD, ref, DevArch pin,
time zone, thresholds, config hash) that the Desktop page draws: commits per day stacked by
kind of work, eras, quiet gaps, releases, turning points, the hour-by-weekday rhythm,
people (humans, coding agents, bots), the most-changed files and practice health.

Surfaces:
* ``/ag4te list | show <project> | status <project> | dig <repo> [project]``
* ``ag4te_dig`` tool: read-only summary of a finished dig (or the list of digs).
* ``ag4te_show`` tool: point the open Desktop page at a section or item.
* ``ag4te_blast_radius`` tool: read-only change coupling for a dug repository.
* Desktop page (``desktop/plugin.js``) backed by ``dashboard/plugin_api.py``.

Each dig also measures change risk with DevArch (``devarch hotspots``, one more read of the
same history): which files change together, where rework breeds, how people, agents and bots
compare, and who holds each subsystem's knowledge. The four readings are folded into
``dig.json`` next to the strata; the step is an enrichment, so when it fails the dig still
finishes, the delta still rolls, and the page says to dig again.

Safety: repositories must sit under ``repo_roots``; project names are validated; DevArch runs
with a scrubbed environment (no API keys or tokens) and a per-step timeout; one dig runs at a
time; DevArch's LLM, network and serve commands are never invoked.

This module is the package's face to Hermes, written on the public Python plugin SDK
(``hermes_sdk``, which Hermes Agent 1.1.0 introduced): it exports ``plugin`` and declares the
command, the three tools and the skill. Everything they answer with is in ``core``, which
imports no Hermes at all. Hermes reaches ``core`` only through the services bound to it at
activation (the plugin's settings, the home that holds ``plugin-data``, and Desktop events)
and through the one fact each call carries: whether its caller is a local surface.
"""

from __future__ import annotations

from typing import Annotated, Literal

from hermes_sdk import CommandContext, Plugin, SetupContext, ToolCall
from pydantic import Field

if __package__:
    from . import core
else:
    # pytest's collector imports this file flat (as "__init__", with the package folder on
    # sys.path) to collect the tests beside it; Hermes always imports it as a package.
    import core

plugin = Plugin()

# The surfaces that act on the user's own machine. Every other caller, known or not, is a chat
# platform: it gets counts and never project names, paths or error text, and cannot dig, resume,
# stop or unlock a dig unless ``allow_dig_on_gateway`` is set.
_LOCAL_PLATFORMS = frozenset({"cli", "local", "tui", "desktop", "acp"})


def _on_chat(ctx: ToolCall | CommandContext) -> bool:
    """True unless the call comes from a local surface; an unknown caller counts as chat.

    Hermes names the calling session on each call. ``session.surface`` is the client (``cli``,
    ``tui``, ``desktop``, ``acp``) or the messaging platform; ``session.platform`` is the platform
    a gateway session is bound to (``local`` for one opened in a Hermes client). A slash command
    also carries the platform and source its dispatcher saw. Nothing is read from the process
    environment, so two sessions served by one process never share an answer.
    """
    facts = []
    try:
        facts += [ctx.session.surface, ctx.session.platform]
    except RuntimeError:
        pass  # no session bound to this call: unknown, so chat
    if isinstance(ctx, CommandContext):
        facts += [ctx.platform, ctx.source]
    return not any(fact.strip().lower() in _LOCAL_PLATFORMS for fact in facts)


@plugin.setup
def _activate(ctx: SetupContext) -> None:
    """Hand ``core`` the serving profile's services for as long as this activation lives."""
    core.bind(ctx.services)
    ctx.on_cleanup(lambda: core.bind(None))


@plugin.command(
    "ag4te",
    description="Dig a repository's history with AG4TE.",
    args_hint="list | show <project> | dig <repo> | stop | resume",
)
def ag4te(ctx: CommandContext, raw_args: str) -> str:
    """List the digs, show or check one, start (dig), stop or resume a dig, or unlock a stale lease."""
    return core.slash(raw_args, chat=_on_chat(ctx))


@plugin.tool(toolset="ag4te", emoji="🪨", summary="Read a finished dig or list the digs")
def ag4te_dig(
    ctx: ToolCall,
    project: Annotated[
        str | None,
        Field(
            description=(
                "Name of a finished dig to read, for example 'my-repo'. Leave it out to list every dig."
            )
        ),
    ] = None,
    detail: Annotated[
        Literal["brief", "full"],
        Field(description="brief (default): a short summary. full: the whole dig, which is large."),
    ] = "brief",
) -> str:
    # One line on purpose: the SDK uses the docstring verbatim as the model-facing description.
    """Read a finished AG4TE dig: a repository's commit history summarised (commits, active days, kinds of work, eras, quiet gaps, practice health). To read a dig the project argument is required: "epoch dig" means project 'epoch'. Leave project out only to list the digs. Read-only. The reply is a short summary; pass detail=full for eras, signals, authors and the rest."""
    return core.dig_tool({"project": project, "detail": detail}, chat=_on_chat(ctx))


@plugin.tool(toolset="ag4te", emoji="🪨", summary="Point the AG4TE page at a section")
def ag4te_show(
    ctx: ToolCall,
    view: Annotated[
        # Literal[tuple(...)] rather than Literal[*views]: the starred form does not even parse on
        # Python 3.10, which the repo's test matrix still uses to collect this package's tests.
        Literal[tuple(core.PANE_VIEWS)],
        Field(description="The page section to show, one of the AG4TE views."),
    ],
    item_id: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=128,
            pattern=f"^{core.ITEM_ID_RE.pattern}$",  # anchored: the schema searches, core fullmatches
            description="Optional item inside the view, for example an era or turning-point id.",
        ),
    ] = None,
) -> str:
    """Point the open, enabled AG4TE Desktop page at a section and optional item id."""
    args = {"view": view} if item_id is None else {"view": view, "item_id": item_id}
    return core.show_tool(args)


@plugin.tool(toolset="ag4te", emoji="🪨", summary="Read-only change coupling for a dug repository")
def ag4te_blast_radius(
    ctx: ToolCall,
    project: Annotated[
        str, Field(description="Name of a finished dig to read, for example 'my-repo'.")
    ],
    paths: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=core.BLAST_MAX_PATH_LEN)]] | None,
        Field(
            min_length=1,
            max_length=core.BLAST_MAX_PATHS,
            description=(
                "Repository-relative file paths or * globs, e.g. 'src/app.py', 'tests/*'. "
                "Leave it out to read the coupled pairs already stored in the dig."
            ),
        ),
    ] = None,
    min_co_changes: Annotated[
        int,
        Field(
            ge=core.BLAST_MIN_CO_CHANGES,
            le=core.BLAST_MAX_CO_CHANGES,
            description="Fewest commits two files must share (default 3).",
        ),
    ] = core.BLAST_DEFAULT_CO_CHANGES,
    min_coupling: Annotated[
        float,
        Field(
            ge=core.BLAST_MIN_COUPLING,
            le=core.BLAST_MAX_COUPLING,
            description=(
                "Lowest coupling to list, as a share of the anchor's commits (default 0.4)."
            ),
        ),
    ] = core.BLAST_DEFAULT_COUPLING,
) -> str:
    """Read-only: which files change together with files of a dug repository (change coupling). Give project and paths (repository-relative file paths or * globs) to measure them now with DevArch; leave paths out to read the coupled pairs already stored in the dig. The reply lists each coupled file with its shared commits, coupling share and whether it is a test or doc companion. Reads the repository; changes nothing."""
    args = {"project": project}
    if paths is not None:
        args["paths"] = list(paths)
    return core.blast_tool(args, chat=_on_chat(ctx))


plugin.skill(
    "ag4te",
    "skills/ag4te/SKILL.md",
    description="Read repository history and guide the AG4TE Desktop page.",
)
