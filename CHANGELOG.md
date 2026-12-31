# Changelog

All notable changes to DevArch Framework will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.4.1] - Unreleased readiness candidate

- Compare local digs against a rolling baseline with `devarch dig --delta`: new code and merge commits by conventional-commit kind and scope, new signals, and whether any measured era boundary moved, written to `projects/<name>/data/latest.json`. `--roll` advances the baseline after a successful dig, so each run reports only work since the last one. `devarch extract-sessions --since <timestamp>` reads only session files modified at or after that time (#126).
- Map change risk from git history with `devarch hotspots --repo <path> --json`: change coupling (directional, `co_changes / commits(a)`, sweeps of more than 50 files left out), a rework and bug-breeding risk map (`churn × fix density × 14-day rework`, lockfiles and generated files left out and counted), a human vs. agent vs. bot quality audit (72-hour rework, median change size, test-touch ratio, each with its sample `n`), and ownership decay with a 90-day half-life, `bus_factor`, and `single-owner` / `stale` alerts. `devarch blast-radius --repo <path> <file-or-glob>…` lists the files that change with the given files and their test and doc companions. Both are deterministic (git only), take an `--identity-map` for author classification, and `--as-of` fixes the decay moment.
- AG4TE Hermes plugin 0.4.0: **Dig what’s new** in Hermes Desktop compares the selected repository with its previous successful dig and lists the new commits, new signals and any era boundaries that moved; a failed or cancelled dig leaves the baseline intact. The plugin pins DevArch to `2de71ce` (delta digs plus change risk) and `devarch-constraints.txt` is bound to that commit with the recipe in its header (re-resolved: identical pins). Each dig now also measures change risk with `devarch hotspots` (an enrichment: if it fails the dig still finishes and the delta still rolls) and folds four bounded readings into `dig.json`: change coupling, a rework and bug-breeding risk map, a human vs. agent vs. bot quality audit with explicit `n`, and knowledge decay with bus factor and single-owner/stale alerts. Desktop gains a cross-filtering era window with an era-vs-prior-era delta strip and a **Clear filter** pill (Escape clears it), **Change coupling**, **Rework and bug breeding**, **Human vs. agent quality** and **Knowledge decay and bus factor** cards (a dig made before these readings asks to re-dig), five calibrated slice-color presets with dark and light sets (Geode, Ochre Strata, Okabe-Ito, Mineral Studio, Signal Focus) and a per-slice customizer in a **Colors** popover kept under `ag4te.palette.v1`, and the real `icon.png` as its brand mark (served by `GET /icon`, with a JSON twin for Desktop's REST door; the inline SVG glyph is gone). The dark theme now reads its palette from a `color(srgb …)` text colour too. A new read-only `ag4te_blast_radius` tool lists the files that change with given paths of a dug repository (paths validated: no `..`, no leading dash; reads under `repo_roots` only). A headless preview (`scripts/desktop-preview/render.mjs`) renders the 1440×900 screenshots from an invented sample dig and checks them: no console errors, no overflow, no clipped text, the icon decoded, the popover unclipped, a preset or slice colour repainting the SVG live.
- The AG4TE Hermes plugin is declared on Hermes' public Python plugin SDK (`hermes_sdk`) and requires Hermes `>= 1.1.0`. `__init__.py` now exports a module-level `hermes_sdk.Plugin` that declares `/ag4te`, `ag4te_dig`, `ag4te_show`, `ag4te_blast_radius` and the skill under the same names, and the plugin reads its settings, the profile home and Desktop events through the SDK's services instead of Hermes internals. That is what the Hermes catalog's `hermes plugins validate --require-sdk` gate asks for (it rejects plugins without the SDK from 2027-01-31). The guards are unchanged: repositories under `repo_roots` only, no `..` and no leading dash in paths, chat platforms get counts and summaries and cannot dig, resume, stop or unlock unless `allow_dig_on_gateway` is set, and the caller is now identified per call from the session Hermes binds rather than from process environment variables. Tool schemas come from the SDK's typed declarations, so an unknown argument or an out-of-range number is refused before the tool runs. Everything the tools answer with moves unchanged into `core.py`, which imports no Hermes and still runs in the plain test environment; digs stay in `<HERMES_HOME>/plugin-data/ag4te`, one folder for every profile, as before. A failed Desktop event no longer fails the dig reply that caused it. New offline tests run the tools and the command through `hermes_sdk.testing.TestHost` (36 cases), and CI pins Hermes v1.1.2 and validates with `--require-sdk`. The floor keeps an older Hermes safe: it refuses to install this release, holds an update back, and does not load a copy that is too new, so a home on AG4TE `0.2.0` stays there until Hermes is updated.
- README quick start is one install line: `hermes plugins install ag4te` for the Hermes Desktop plugin, and `pipx install "git+https://github.com/KyaniteLabs/ag4te.git"` for the `devarch` command line, which is not published on PyPI. The clone-and-editable-install block moves to Contributing (build from source), the plugin README installs from the catalog instead of a symlinked checkout (that moves to Plugin development), and `llms.txt` carries both lines.
- `sync` checks the project database for the `commits` table before running the analysis vectors, so a project that was never mined fails the run with one actionable line instead of six `no such table: commits` failures. Regression tests pin a non-zero exit when a registered repository path is missing, and `project-summaries.json` lists only projects that were actually mined.
- `devarch sync` reads the projects registered in `./config/profile.json` in the working directory before the package's own profile. In an editable install (`pip install -e .`, the documented setup) the package profile always exists, so it shadowed the user's: sync ran the developer's registered projects, and `devarch sync --project <name>` answered `Unknown project` for a project the user had registered. The regression tests run the installed CLI from a workspace with its own profile, and the installed-wheel check asserts the wheel ships no `config/profile.json`.
- `devarch sync` no longer crashes on a console that cannot encode its arrows and check marks (a cp1252 Windows console raised `UnicodeEncodeError` after the projects were already built). Characters the console cannot represent degrade instead of raising.

- `devarch serve` exits non-zero and reports that nothing is serving when Datasette cannot start (for example when the port is already in use), instead of printing the launch line and exiting 0.
- Apply Git mailmaps and configured author aliases, classify raw identities, and debounce human, bot and agent handoffs (#77). Commit dates come from epoch seconds, so out-of-range timezone offsets in old history no longer break mining. Sync uses the selected profile; mining disables signature programs and external diff/text conversion for Git logs.

- Scope default session extraction to the configured repository, with `--all-projects` as an opt-in; fix leading-dash option values and duplicate error prefixes (#75).
- Filter harness blocks in linear time, including a truncated block that opens a message, and identify SDK and subagent messages in extracted narratives (#76). Unknown entrypoints stay human, `--include-subagents` keeps subagent sidechain content, and malformed entries are counted separately. An unclosed tag no longer shields later harness blocks, prose that starts with an unrelated tag such as `<command-line>` is kept, and blank lines are not counted as malformed.

- Discover nested Claude Code sessions, with optional project and subagent filters (#75). Default discovery follows Claude Code's folder naming, including long hashed paths.

- Apply documented sync settings and warn when profiles use deprecated or unknown keys (#73). Mistyped setting values fail before anything is written.

- Continue syncing healthy projects after a failure, report the cause and return a failing exit status (#72). A repository with no commits yet is skipped, not failed; a missing repository still fails the run. When any project fails, sync says which projects `global/` reflects. Sync and cascade mine through the same checks as `mine`: shallow clones are refused and the coverage manifest is rebound to the newly mined bytes.

- Accept bare Git mirrors in sync and pipeline mining while preserving errors for corrupt checkouts (#71). Mining ignores an inherited `GIT_DIR` or other Git location variables, and `mine` and sync name the enclosing repository when pointed at a subfolder. Repository paths that are not valid UTF-8 are compared exactly.

- AG4TE Hermes plugin 0.3.0: agent dig reads and progress refresh the open Desktop page through local events; `ag4te_show` points it at a section or item, with live events taking priority over pending REST responses (Forgejo #53).
- Stop the AG4TE plugin's dig lease from sending Ctrl-C on Windows. It checked whether a lease owner was alive with `os.kill(pid, 0)`, which on Windows is `CTRL_C_EVENT` to the whole console group, so it interrupted Hermes itself. It now asks Windows with `OpenProcess`/`GetExitCodeProcess`.
- Harden the AG4TE Hermes plugin after review: chat platforms (and any platform not known as local) can no longer stop a dig, and get summaries without paths, error text or author names; one dig at a time now holds across Hermes processes through a workspace lease; two repositories with the same folder name no longer share a project; a small era beside a large one keeps a 3px band in the stone; the layout regression runs on a sanitized fixture instead of host data; tests no longer name real people; the plugin pins DevArch to the catalog-reviewed commit (`d884f9a`).
- Rename the repository to AG4TE (`KyaniteLabs/ag4te`). The `devarch` command and the `devarch-framework` package keep their names.
- Draw the AG4TE plugin's stone as an iris agate: one band per era, oldest at the rim, laid out in time order with each kind of work sized by its share of the era's commits. Classify plain imperative commit subjects ("Add…", "Fix…") as kinds of work, and pin the plugin to that DevArch commit (`6dd2299`).
- Add the AG4TE Hermes plugin (`plugins/ag4te-hermes`) and fix the commit data model: the Git extractor records email and parents, dates keep their UTC offset, era signals sort by instant, and SDLC practices are word-bounded with merges left out.

- Fix QA regressions from #90: `global-viz` and `multi-project-dashboard` now resolve their templates against the installed package (they failed outside the repo source root); `sync` accepts the README-documented `path` profile key as an alias for `repo_path`, validates `name` and the repository location as nonempty strings before any filesystem writes, and reports malformed project entries with actionable errors instead of `KeyError`/`TypeError` tracebacks; `serve` passes datasette's `--setting` as two arguments so the server actually starts.
- Parse ISO-8601 and legacy Git-log commit timestamps in agent benchmarks, and report malformed dates with commit context instead of silently dropping rows.
- Hermes plugin: refuse gateway slash mining when the session source is a messaging channel even if the platform is local; lock the report ledger across processes; rebuild corrupt signal artifacts without a remine.

- Name the installed `devarch` binary in every CLI error/hint (was the retired `archaeology` name); replace PyPI badges and links — the package is not published — with GitHub release equivalents; point the docs page canonical at the live GitHub repo; keep the public source line GitHub-only.

- Bind analysis, reports and visualizations to exact inputs; reject stale A-to-B runs.
- Disable unsafe legacy dashboard/static publishing, cascade and opportunity profiling before side effects; remove the active Markdown viewer and wildcard API CORS.
- Validate installed history HTML without a source-relative Node dependency.
- Correct package/documentation metadata to Apache-2.0. Released under Apache-2.0 since 2026-06-02 (PR #54); the initial MIT grant from 2026-04-29 remains in effect for copies obtained before that date.
- Add installed-wheel checks to native Python3.12 CI and remove suppressed CI failures.
- `devarch fetch-github` accepts the README's positional `<owner>` form and keeps `--owner` and `ARCHAEOLOGY_GITHUB_OWNER`. A missing owner, a blank owner, or a fetch that returns no repositories now fails with a clear error instead of writing an empty dataset, and an existing `github-repos.json` is left untouched; the CLI hints name the owner the command needs.
- Split the master dashboard and benchmark renderers into focused pieces, add Ruff statement limits and a CI source-size check, and give visualization, validation, report-format, and analysis failures concrete retry commands.

## [0.4.0] - 2026-10-01 — Evidence integrity

Fix full-history mining for bare repositories/worktrees, reject shallow coverage, bind extraction artifacts, reconcile CSV/SQLite metrics, and generate portable measured visualizations. Replace unsupported agent/ML/quality assertions with explicit uncertainty. See [release notes](docs/RELEASE_0.4.0.md) for output compatibility and validation.

## [0.3.1] - 2026-05-12

### Changed
- **Pipeline service owns every verb**: `cascade`, `sync` and `serve` moved from inline CLI orchestration onto `archaeology/pipeline.py` (`prepare_serve`, `cascade`, `sync`), joining init/mine/build-db/signals/analyze/visualize/report/audit. CLI output is byte-identical — pinned by the adapter characterization golden, extended to the three verbs — and the sync flow gained hermetic service-level tests (its profile resolution reads the package's own `config/profile.json` first, so the golden pins only its error path).

### Security
- **CLI project-name validation**: the CLI now validates project names the way the MCP server does. `devarch init ../escape` used to create `projects/../escape`, outside `projects/`, and `demo --project ../x --force` could write files there. Every CLI command that takes a project name (`init`, `demo`, `public-case-study`, `audit`, `mine -p`, and the commands that open an existing project) rejects unsafe names before any write, with `Error: Project name …` and exit 1. `create_demo_project` also validates the name itself, which covers `public-case-study` and any other caller. Allowed names are 1–100 characters from `A–Z a–z 0–9 . _ -`, with no `..` and no leading `.` or `-`; `.` used to scaffold into `projects/` itself. Behaviour change: names with spaces or other characters are now refused by the CLI too, and a leading `.` or `-` is now refused by both the CLI and MCP.
- **Path traversal protection**: Added `validate_project_name()` to MCP server — blocks `..`, `/`, and non-alphanumeric characters in project names
- **Workspace validation**: `DEVARCH_WORKSPACE` env var now verified to exist and be a directory
- **Vector name validation**: MCP `query_analysis` tool validates vector names against known list, preventing injection
- **Format parameter validation**: MCP `report` tool validates `fmt` parameter against `html`/`markdown`
- **Git repo validation**: MCP `mine` tool and CLI `mine` command verify `.git` directory exists before extraction
- **Silent failure logging**: `read_json()` in MCP server now logs warnings for JSON decode and file read errors

### SEO/GEO
- **robots meta tag**: `seo_meta()` now includes `<meta name="robots" content="index, follow">` by default
- **Social sharing images**: Added `image` parameter to `seo_meta()` and `seo_software_application()` for `og:image`/`twitter:image`
- **Stage 06 visualization rewrite**: `generate_visualization.py` now uses design system with full SEO tags, accessibility, and theme support (was 17% SEO score, now ~95%)

### Error Handling
- **Git extraction**: Added try-except around `extract_git_log` and `extract_git_log_with_stats` in CLI (8 locations)
- **JSON parsing**: Added `json.JSONDecodeError` handling in CLI for config/data file reads (8 locations)
- **Database errors**: Added `sqlite3.Error` logging in `analysis_runner._query_db()` when verbose mode is active

### Changed
- **One pipeline service behind the CLI and MCP adapters.** `archaeology/pipeline.py` now owns project-directory resolution, input validation and the init, mine, build-db, signals, analyze, visualize, report, audit and run-pipeline operations, and raises `PipelineError` for caller-fixable failures. `cli.py` and `mcp_server/tools.py` keep only click parsing and echo, and dict shaping. Observable behaviour of both surfaces is unchanged and pinned by `tests/golden/pipeline_contract.json`; the differences between them (in-process vs subprocess build, unexpanded vs expanded repo path, separate visualize and report renderers) are kept as explicit parameters. `mcp_server/project_utils.py` re-exports the workspace helpers from the service.
- **Removed the standalone stage scripts and committed stage outputs.** `stages/0{4..8}-*/*.py` (5 scripts, 2,042 lines) were independent copies of the pipeline. They imported nothing from `archaeology`, nothing in the repo or docs ran them, and the `devarch` CLI is the supported implementation. The 20 committed working artifacts under `stages/*/output/` (sample CSVs, a SQLite database, generated HTML and Markdown) are removed, and `.gitignore` now keeps stage outputs local. The stage `CONTEXT.md` contracts and each `output/.gitkeep` stay.
- **Single version source**: `/api/health` and the global insights payload reported a hard-coded `1.0.0` from `archaeology/api.py`. They now report `archaeology.__version__` (0.3.1). The unused `__version__ = "1.0.0"` in `scripts/content/__init__.py` is removed.
- **CLI command name**: hints and errors named a nonexistent `archaeology` command. The installed command is `devarch` (`setup.py` console_scripts). Fixed in `cli.py`, `demo.py`, `report.py` and the demo fixture READMEs. The "Run 'devarch init …' first" error now formats the project name: it was a plain string that printed `{project_name}` literally.
- **Executable README**: a `bash readme-test` block (offline demo plus signals) runs in CI on every change through the shared profile's Layer 3 step. It pins the corrected hint text.
- **Consistent branding**: Standardized to "DevArch Framework" across all 36 references (was mixed with "Development Archaeology")
- **Author attribution**: Standardized to "Simon Gonzalez De Cruz" across setup.py, LICENSE, and generated HTML
- **Version in footers**: HTML templates show "DevArch Framework v0.3.1" (bumped with this version train; no artifacts have been tagged)
- **Third-party acknowledgments**: Added dependency attribution section to README.md

## [0.3.0] - 2026-05-11

### Changed
- **ICM refactoring**: CLAUDE.md reduced from 192 to 92 lines (pure L0 map)
- **Workspace siloing**: CONTEXT.md now routes to 5 workspaces (extraction, analysis, reporting, multi-project, setup)
- **Token management**: Explicit "When doing X, skip Y" guidance in routing tables
- **L3/L4 separation**: All 9 stage contracts now distinguish reference material from working artifacts
- **Handoff documentation**: Added `docs/decisions.md` with 7 architecture decision records
- **Reference extraction**: Moved Core Concepts to `shared/concepts.md`, Sync Rules to `shared/sync-rules.md`

### Added
- `docs/decisions.md` — Architecture decision records (7 ADRs)
- `shared/concepts.md` — L3 reference for core framework concepts
- `shared/sync-rules.md` — L3 reference for sync parity and git hygiene
- `stages/09-strategy/references/strategy-sections.md` — Strategy report section definitions
- `.gitkeep` files in all 9 stage output/ directories
- ICM layer declaration table in CLAUDE.md

### Removed
- Core Concepts section from CLAUDE.md (moved to shared/concepts.md)
- Sync Rules section from CLAUDE.md (moved to shared/sync-rules.md)
- Epoch Data Tracking section from CLAUDE.md (moved to shared/sync-rules.md)
- ICM Compliance meta-section from CLAUDE.md (replaced by ICM layer table)

## [0.2.0] - 2026-05-03

### Added
- **Complete CLI** with 19 commands for full archaeology workflow
- **6 Analysis Vectors**: SDLC Gap Finder, ML Pattern Mapper, Agentic Workflow Analyzer, Formal Terms Mapper, Source Archaeologist, YouTube Correlator
- **Era System**: Detect and track distinct phases in repository evolution
  - Era scanner with semantic pattern matching
  - Era cascade for propagating labels across files
  - Era mapper for visualizing era boundaries
- **Signal Detection**: 5 heuristics for identifying noteworthy patterns
  - Temporal gaps in commit activity
  - Velocity shifts in development pace
  - Author changes and collaboration patterns
  - Scope changes in file modifications
  - External data correlations
- **Audit System**: Severity-based validation (CRITICAL, HIGH, MEDIUM, LOW)
- **Multi-Project Sync**: Aggregate findings across multiple repositories
- **Visualization**: Template-based HTML report generation
- **Demo Generation**: Create synthetic projects for testing
- **Database Inspection**: Datasette integration for interactive exploration
- **Supplementary Data**: Correlate external data (fitness, YouTube, calendar)
- **Local Pipeline**: Inspect GitHub Actions pipelines locally
- **Public Case Study**: Export sanitized versions for sharing

### Changed
- Improved error handling throughout the CLI
- Enhanced database schema for better query performance
- Updated analysis vector templates for consistency

### Fixed
- Era detection false positives in semantic scanning
- Signal detection edge cases for sparse repositories
- Database migration issues between versions

## [0.1.0] - 2026-04-XX

### Added
- Initial release
- Basic git history mining
- SQLite database storage
- Signal detection framework
- Analysis vector system
- CLI scaffolding

[Unreleased]: https://github.com/KyaniteLabs/ag4te/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/KyaniteLabs/ag4te/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/KyaniteLabs/ag4te/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/KyaniteLabs/ag4te/releases/tag/v0.1.0
