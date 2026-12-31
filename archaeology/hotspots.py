"""Change risk read from git history: coupling, rework, contributors and ownership.

One ``git log --numstat`` walk feeds four deterministic analyses, none of which calls a model
or the network:

* change coupling: the files that change together. ``blast-radius`` asks it for given paths.
* rework risk: the files where churn, fixes and quick re-touches pile up.
* contributor quality: how people, agents and bots compare on rework, size and tests.
* ownership risk: who holds each subsystem's knowledge, decayed with a 90-day half-life.

Merges are bookkeeping, and a commit touching more than ``max_commit_files`` files is a sweep
(a reformat touches everything and would couple everything): both are left out and counted.
Lockfiles, minified bundles, source maps and build output are noise everywhere here.

Authors are merged the way DevArch merges them (``.mailmap``, then a shared email) plus an
optional identity map: the ``identity_map.json`` schema with ``aliases`` and
``agent_identities``, extended with ``bot_identities`` (names, emails or ``*`` patterns) and
``classes`` (``human``, ``agent`` or ``bot`` by name or email). Without a map DevArch's own
rules classify: a ``[bot]`` account is a bot, a listed agent is an agent, the rest are people.
"""

from __future__ import annotations

import fnmatch
import json
import re
import statistics
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

from .classifiers.era_detector import _identity_class
from .classifiers.work_kind import kind_of
from .extractors.git import read_numstat_log

MAX_COMMIT_FILES = 50
MIN_CO_CHANGES = 3
MIN_COUPLING = 0.40
REWORK_WINDOW_DAYS = 14
FOLLOWUP_WINDOW_HOURS = 72
HALF_LIFE_DAYS = 90.0
STALE_DAYS = 90
ACTIVE_DAYS = 365
NAMED_AGENT_MIN_COMMITS = 5
DEFAULT_MAX_COMMITS = 20000
PATH_CAP, NAME_CAP, SUBSYSTEM_CAP = 160, 80, 60
SUBSYSTEMS_SHOWN, PAIRS_SHOWN, RISK_SHOWN, AGENTS_SHOWN = 12, 20, 10, 8
DAY = 86400.0

COUPLING_METRIC = (
    "directional: a_to_b = co_changes / commits(a), the share of a's commits that also change "
    "b; coupling is the larger of the two directions. A pair is listed when co_changes >= "
    "min_co_changes and coupling >= min_coupling."
)
REWORK_METRIC = (
    "risk_score = churn_norm * fix_density * rework_14d_rate, where churn_norm is the file's "
    "lines changed as a share of the busiest file's, fix_density is the share of its commits "
    "whose subject is a fix or revert, and a commit is 14-day rework when the same file was "
    "changed within the previous 14 days."
)
QUALITY_METRIC = (
    "a commit is reworked within 72h when a file it touched is changed again within 72 hours by "
    "a later non-merge, non-bot commit (a follow-up); fix_72h narrows that to follow-ups whose "
    "subject is a fix or revert. Rates are over commits that touch at least one tracked file (n)."
)
OWNERSHIP_METRIC = (
    "each commit weighs 0.5 ** (age_days / 90) at as_of; bus_factor is the fewest authors whose "
    "decayed weight reaches half of a subsystem's total. Bots and merges are left out."
)

LOCKFILES = frozenset(
    """package-lock.json npm-shrinkwrap.json packages.lock.json pnpm-lock.yaml yarn.lock
    bun.lock bun.lockb uv.lock poetry.lock Pipfile.lock pdm.lock Cargo.lock go.sum composer.lock
    Gemfile.lock Podfile.lock mix.lock gradle.lockfile flake.lock devarch-constraints.txt""".split()
)
_NOISE_RE = re.compile(r"(^|/)(dist|build|vendor|node_modules)/|\.(min\.js|min\.css|map)$")
TEST_PATH_RE = re.compile(
    r"(^|/)(tests?|__tests__|spec|e2e)/|(_test|\.test|\.spec)\.[a-z]+$|(^|/)test_[^/]+\.py$"
)
DOC_PATH_RE = re.compile(r"(^|/)(docs?/|README|CHANGELOG)|\.mdx?$", re.I)
_TRAILER_RE = re.compile(r"\s*(.*?)\s*<([^>]*)>\s*$")
# Addresses that stand for a service rather than one account never join two spellings.
SHARED_EMAILS = frozenset(("", "noreply@github.com"))
BUCKET_OF = {"human": "people", "agent": "agents", "bot": "bots"}
_MAP_SHAPES = {"aliases": dict, "agent_identities": list, "bot_identities": list, "classes": dict}


def _r4(value: float) -> float:
    return round(value, 4)


def _key(name: str, email: str) -> tuple[str, str]:
    return name[:NAME_CAP], email[:NAME_CAP]


def is_noise(path: str) -> bool:
    """Lockfiles, minified bundles, source maps and build output: never read as source."""
    return path.rsplit("/", 1)[-1] in LOCKFILES or bool(_NOISE_RE.search(path))


def role_of(path: str) -> str:
    """``test``, ``doc`` or ``source``: what a coupled file is to the file it moves with."""
    if TEST_PATH_RE.search(path):
        return "test"
    return "doc" if DOC_PATH_RE.search(path) else "source"


def subsystem_of(path: str) -> str:
    """The top-level folder a file belongs to; loose files sit in ``(root)``."""
    return path.split("/", 1)[0][:SUBSYSTEM_CAP] if "/" in path else "(root)"


def parse_log(text: str) -> list[dict]:
    """Commits from ``read_numstat_log``, oldest first.

    Each carries its author time (UTC), the author as git resolved it (``.mailmap`` applied),
    the parent count, per-file line counts (binary files count as 0 lines), co-author and
    Generated-by trailers, and the kind of work its subject describes.
    """
    out = []
    for record in text.split("\x1e"):
        if not record.strip():
            continue
        head, _, body = record.partition("\n")
        fields = head.split("\x1f")
        if len(fields) < 7:
            continue
        try:
            when = datetime.fromtimestamp(int(fields[1]), timezone.utc)
        except (ValueError, OverflowError, OSError):
            continue
        files = []
        for line in body.splitlines():
            parts = line.split("\t", 2)
            if len(parts) == 3 and parts[2]:
                # binary files show "-" where a line count would be
                files.append(
                    (
                        parts[2],
                        int(parts[0]) if parts[0].isdigit() else 0,
                        int(parts[1]) if parts[1].isdigit() else 0,
                    )
                )
        co = []
        for item in fields[6].split("\x1d"):
            match = _TRAILER_RE.match(item)
            if match and (match[1] or match[2].strip()):
                co.append(_key(match[1].strip(), match[2].strip()))
        generated = fields[7] if len(fields) > 7 else ""
        out.append(
            {
                "sha": fields[0],
                "t": when,
                "name": fields[2].strip()[:NAME_CAP],
                "email": fields[3].strip()[:NAME_CAP],
                "parents": len(fields[4].split()),
                "subject": fields[5],
                "kind": kind_of(fields[5]),
                "files": files,
                "co": co,
                "generated_by": [
                    g.strip()[:NAME_CAP] for g in generated.split("\x1d") if g.strip()
                ],
            }
        )
    out.sort(key=lambda c: (c["t"], c["sha"]))
    return out


def load_identity_map(path) -> dict | None:
    """Read an identity map, refusing anything that is not a JSON object."""
    if not path:
        return None
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"identity map {path} is not valid JSON: {exc.msg}") from exc
    if not isinstance(doc, dict):
        raise ValueError(f"identity map {path} must be a JSON object")
    return doc


class Identities:
    """Who wrote what: (name, email) spellings folded into people, agents and bots.

    Spellings that share an email are one author. An identity map's ``aliases`` fold spellings
    into a canonical name; its ``classes`` and ``bot_identities`` say what each spelling is. A
    group that mixes classes is read by its most specific member: bot, then agent, then person.
    """

    def __init__(self, commits: list[dict], *, bots=(), identity_map: dict | None = None):
        identity_map = identity_map or {}
        for key, shape in _MAP_SHAPES.items():
            value = identity_map.get(key)
            if value is not None and not isinstance(value, shape):
                kind = "an object" if shape is dict else "a list"
                raise ValueError(f"identity map: {key} must be {kind}, not {type(value).__name__}")
        patterns = [str(b).strip().casefold() for b in bots if str(b).strip()]
        patterns += [
            str(b).strip().casefold()
            for b in (identity_map.get("bot_identities") or [])
            if str(b).strip()
        ]
        aliases = {
            str(k).strip().casefold(): str(v).strip()
            for k, v in (identity_map.get("aliases") or {}).items()
            if str(k).strip() and str(v).strip()
        }
        agents = {
            str(a).strip().casefold()
            for a in (identity_map.get("agent_identities") or [])
            if str(a).strip()
        }
        classes = {
            str(k).strip().casefold(): str(v).strip().lower()
            for k, v in (identity_map.get("classes") or {}).items()
        }
        classes = {k: v for k, v in classes.items() if v in BUCKET_OF}
        self.basis = "identity_map" if identity_map else "devarch"

        counts: Counter = Counter()
        for c in commits:
            counts[_key(c["name"], c["email"])] += 1
            for co in c["co"]:
                counts[_key(*co)] += 0
        keys = sorted(counts)
        parent = list(range(len(keys)))
        targets: dict[str, int] = {}

        def find(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def union(i: int, j: int) -> None:
            ri, rj = find(i), find(j)
            if ri != rj:
                parent[rj] = ri

        def node_for(target: str) -> int:
            if target not in targets:
                targets[target] = len(parent)
                parent.append(len(parent))
            return targets[target]

        by_email: dict[str, int] = {}
        for i, (name, email) in enumerate(keys):
            em = email.casefold()
            if em not in SHARED_EMAILS:
                if em in by_email:
                    union(by_email[em], i)
                else:
                    by_email[em] = i
            for alias in (name.casefold(), em):
                if alias in aliases:
                    union(i, node_for(aliases[alias].casefold()))
        for i, (name, email) in enumerate(keys):  # a spelling that already is the canonical name
            for alias in (name.casefold(), email.casefold()):
                if alias in targets:
                    union(i, targets[alias])

        def pair_class(name: str, email: str) -> str:
            for alias in (name.casefold(), email.casefold()):
                if alias in classes:
                    return classes[alias]
            if any(
                fnmatch.fnmatchcase(name.casefold(), p) or fnmatch.fnmatchcase(email.casefold(), p)
                for p in patterns
            ):
                return "bot"
            return _identity_class(name, email, "", agents)

        groups: dict[int, list[int]] = defaultdict(list)
        for i in range(len(keys)):
            groups[find(i)].append(i)
        self.display: dict[int, str] = {}
        self.kind: dict[int, str] = {}
        self.index: dict[tuple[str, str], int] = {}
        for root, members in groups.items():
            names, canonical, kinds = Counter(), Counter(), set()
            for i in members:
                names[keys[i][0]] += counts[keys[i]]
                kinds.add(pair_class(*keys[i]))
                self.index[keys[i]] = root
                for alias in (keys[i][0].casefold(), keys[i][1].casefold()):
                    if alias in aliases:
                        canonical[aliases[alias]] += 1
            if canonical:
                name = sorted(canonical)[0]
            else:  # the name they use most, preferring the fuller one
                name = sorted(names, key=lambda n: (-names[n], -len(n.split()), -len(n), n))[0]
            self.display[root] = (name or keys[members[0]][1] or "unknown")[:NAME_CAP]
            self.kind[root] = "bot" if "bot" in kinds else "agent" if "agent" in kinds else "human"

    def of(self, name: str, email: str) -> int | None:
        return self.index.get(_key(name, email))


def _prepare(
    commits: list[dict], ids: Identities, max_commit_files: int
) -> tuple[list[dict], dict]:
    """Mark every commit and return the ones the file-level analyses read, with the counts."""
    merges = mega = 0
    noise: set[str] = set()
    eligible = []
    for c in commits:
        c["who"] = ids.of(c["name"], c["email"])
        c["co_ids"] = sorted(
            {i for i in (ids.of(*co) for co in c["co"]) if i is not None} - {c["who"]}
        )
        c["merge"] = c["parents"] > 1
        c["mega"] = not c["merge"] and len(c["files"]) > max_commit_files
        c["tracked"] = []
        for path, added, deleted in c["files"]:
            if is_noise(path):
                noise.add(path)
            else:
                c["tracked"].append((path[:PATH_CAP], added, deleted))
        c["size"] = sum(a + d for _, a, d in c["files"])
        if c["merge"]:
            merges += 1
        elif c["mega"]:
            mega += 1
        else:
            eligible.append(c)
    stats = {
        "read": len(commits),
        "merges": merges,
        "mega_commits_excluded": mega,
        "considered": len(eligible),
        "noise_paths_excluded": len(noise),
        "max_commit_files": max_commit_files,
        "capped_at": None,
    }
    return eligible, stats


def _pair_counts(eligible: list[dict]) -> tuple[Counter, Counter]:
    """Per-file commit counts and per-pair co-change counts over the commits read."""
    commits_of: Counter = Counter()
    pairs: Counter = Counter()
    for c in eligible:
        files = sorted({p for p, _, _ in c["tracked"]})
        commits_of.update(files)
        pairs.update(combinations(files, 2))
    return commits_of, pairs


def change_coupling(
    eligible: list[dict],
    *,
    min_co: int = MIN_CO_CHANGES,
    min_coupling: float = MIN_COUPLING,
    top: int = PAIRS_SHOWN,
) -> dict:
    """File pairs that change together, each with both directions of its coupling."""
    commits_of, pairs = _pair_counts(eligible)
    rows = []
    for (a, b), co in pairs.items():
        if co < min_co:
            continue
        a_to_b, b_to_a = co / commits_of[a], co / commits_of[b]
        if max(a_to_b, b_to_a) < min_coupling:
            continue
        rows.append(
            {
                "a": a,
                "b": b,
                "co_changes": co,
                "commits_a": commits_of[a],
                "commits_b": commits_of[b],
                "a_to_b": _r4(a_to_b),
                "b_to_a": _r4(b_to_a),
                "coupling": _r4(max(a_to_b, b_to_a)),
                "stronger": "a_to_b" if a_to_b >= b_to_a else "b_to_a",
            }
        )
    rows.sort(key=lambda r: (-r["coupling"], -r["co_changes"], r["a"], r["b"]))
    return {
        "metric": COUPLING_METRIC,
        "min_co_changes": min_co,
        "min_coupling": min_coupling,
        "files": len(commits_of),
        "pairs_total": len(rows),
        "pairs": rows[:top],
    }


def rework_risk(
    eligible: list[dict], *, window_days: int = REWORK_WINDOW_DAYS, top: int = RISK_SHOWN
) -> dict:
    """Files scored by churn, fix density and 14-day rework, with every input shown."""
    per_file: dict[str, dict] = {}
    for c in eligible:
        is_fix = c["kind"] == "fix"
        for path, added, deleted in c["tracked"]:
            # a path appears once per commit, so the times stay in commit order
            row = per_file.setdefault(path, {"commits": 0, "lines": 0, "fix": 0, "times": []})
            row["commits"] += 1
            row["lines"] += added + deleted
            row["fix"] += is_fix
            row["times"].append(c["t"])
    max_lines = max((r["lines"] for r in per_file.values()), default=0)
    rows = []
    for path, r in per_file.items():
        times = r["times"]
        reworked = sum(
            1
            for i in range(1, len(times))
            if (times[i] - times[i - 1]).total_seconds() <= window_days * DAY
        )
        n = r["commits"]
        fix_density, rework_rate = r["fix"] / n, reworked / n
        churn_norm = r["lines"] / max_lines if max_lines else 0.0
        rows.append(
            {
                "path": path,
                "commits": n,
                "lines_changed": r["lines"],
                "fix_commits": r["fix"],
                "fix_density": _r4(fix_density),
                "rework_14d_commits": reworked,
                "rework_14d_rate": _r4(rework_rate),
                "churn_norm": _r4(churn_norm),
                "risk_score": _r4(churn_norm * fix_density * rework_rate),
                "role": role_of(path),
            }
        )
    rows.sort(key=lambda r: (-r["risk_score"], -r["lines_changed"], r["path"]))
    return {
        "metric": REWORK_METRIC,
        "window_days": window_days,
        "sample_size": len(rows),
        "axes": {
            "lines_changed": [0, max_lines],
            "fix_density": [0.0, 1.0],
            "rework_14d_rate": [0.0, 1.0],
        },
        "files": rows[:top],
    }


def _followups(eligible: list[dict], ids: Identities) -> tuple[dict, dict]:
    """Per tracked file, its non-bot touches in order; per commit, the touches that followed it."""
    by_path: dict[str, list] = defaultdict(list)
    for ci, c in enumerate(eligible):
        if ids.kind[c["who"]] != "bot":
            for path, _, _ in c["tracked"]:
                by_path[path].append((c["t"], c["sha"], ci))
    successors: dict[int, list] = defaultdict(list)
    for touches in by_path.values():
        for (_, _, ci), nxt in zip(touches, touches[1:]):
            successors[ci].append(nxt)
    return by_path, successors


def _quality(
    items: list[tuple[int, dict]],
    eligible: list[dict],
    ids: Identities,
    by_path: dict,
    successors: dict,
    window: float,
) -> dict:
    """Rework, size and test-touch figures for one set of commits, with the samples they rest on."""
    sizes, scored, reworked, fixed, tests = [], 0, 0, 0, 0
    for ci, c in items:
        sizes.append(c["size"])
        if not c["tracked"]:
            continue
        scored += 1
        if any(TEST_PATH_RE.search(p) for p, _, _ in c["tracked"]):
            tests += 1
        if ids.kind[c["who"]] == "bot":  # a bot's touch is not in by_path; find what came after it
            key = (c["t"], c["sha"])
            later = []
            for path, _, _ in c["tracked"]:
                touches = by_path.get(path)
                if touches and bisect_right(touches, key) < len(touches):
                    later.append(touches[bisect_right(touches, key)])
        else:
            later = successors.get(ci, ())
        soon = [nxt for nxt in later if (nxt[0] - c["t"]).total_seconds() <= window]
        reworked += bool(soon)
        fixed += any(eligible[nxt[2]]["kind"] == "fix" for nxt in soon)  # (t, sha, index)
    return {
        "commits": len(items),
        "n": scored,
        "rework_72h_commits": reworked,
        "rework_72h_rate": _r4(reworked / scored) if scored else None,
        "fix_72h_commits": fixed,
        "fix_72h_rate": _r4(fixed / scored) if scored else None,
        "median_change_size": round(float(statistics.median(sizes)), 1) if sizes else None,
        "test_touch_commits": tests,
        "test_touch_ratio": _r4(tests / scored) if scored else None,
    }


def contributor_quality(
    eligible: list[dict],
    ids: Identities,
    *,
    hours: int = FOLLOWUP_WINDOW_HOURS,
    min_named: int = NAMED_AGENT_MIN_COMMITS,
) -> dict:
    """People, agents and bots side by side on rework, change size and tests; named agents apart."""
    by_path, successors = _followups(eligible, ids)
    window = hours * 3600.0
    buckets: dict[str, list] = {"people": [], "agents": [], "bots": []}
    authored: dict[int, list] = defaultdict(list)
    for ci, c in enumerate(eligible):
        item = (ci, c)
        buckets[BUCKET_OF[ids.kind[c["who"]]]].append(item)
        if ids.kind[c["who"]] == "agent":
            authored[c["who"]].append(item)
    agent_ids = {i for i, k in ids.kind.items() if k == "agent"}
    # commits a person authored with an agent as co-author: assisted work, counted once
    co_authored = sum(1 for c in eligible if agent_ids.intersection(c["co_ids"]))
    out = {}
    for name, items in buckets.items():
        row = _quality(items, eligible, ids, by_path, successors, window)
        row["agent_assisted"] = co_authored if name == "people" else None
        row["co_authored"] = co_authored if name == "agents" else None
        out[name] = row
    named = []
    for who, items in sorted(authored.items(), key=lambda kv: (-len(kv[1]), ids.display[kv[0]])):
        if len(items) < min_named:
            continue
        row = _quality(items, eligible, ids, by_path, successors, window)
        row["name"] = ids.display[who]
        row["co_authored"] = sum(1 for c in eligible if who in c["co_ids"])
        named.append(row)
    generated = Counter(g for c in eligible for g in c["generated_by"])
    return {
        "metric": QUALITY_METRIC,
        "window_hours": hours,
        "identities": {
            "people": sum(1 for k in ids.kind.values() if k == "human"),
            "agents": len(agent_ids),
            "bots": sum(1 for k in ids.kind.values() if k == "bot"),
        },
        **out,
        "named_agents": named[:AGENTS_SHOWN],
        "generated_by": [
            {"name": g, "commits": n}
            for g, n in sorted(generated.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        ],
    }


def _owner_row(
    name: str, weights: dict, last, recent: set, authors: set, ids: Identities, as_of: datetime
) -> dict:
    ranked = sorted(weights.items(), key=lambda kv: (-kv[1], ids.display[kv[0]]))
    total = sum(w for _, w in ranked)
    held, bus = 0.0, 0
    for _, w in ranked:
        held += w
        bus += 1
        if held >= 0.5 * total:
            break
    days = int((as_of - last).total_seconds() // DAY) if last is not None else None
    alerts = []
    if bus == 1:
        alerts.append("single-owner")
    if days is not None and days > STALE_DAYS:
        alerts.append("stale")
    return {
        "subsystem": name,
        "weight": round(total, 3),
        "bus_factor": bus,
        "top_owner": ids.display[ranked[0][0]] if ranked else None,
        "top_share": _r4(ranked[0][1] / total) if total else None,
        "days_since_touch": days,
        "active_authors": len(recent),
        "authors": len(authors),
        "alerts": alerts,
        "owners": [{"name": ids.display[who], "share": _r4(w / total)} for who, w in ranked[:3]]
        if total
        else [],
    }


def ownership_risk(
    eligible: list[dict],
    ids: Identities,
    *,
    as_of: datetime,
    half_life_days: float = HALF_LIFE_DAYS,
    top: int = SUBSYSTEMS_SHOWN,
) -> dict:
    """Who holds each subsystem's knowledge, decayed with a 90-day half-life, and where it is thin."""
    if as_of.tzinfo is None:
        as_of = as_of.replace(tzinfo=timezone.utc)
    weights: dict[str, dict] = defaultdict(lambda: defaultdict(float))
    last: dict[str, datetime] = {}
    recent: dict[str, set] = defaultdict(set)
    authors: dict[str, set] = defaultdict(set)
    for c in eligible:
        if ids.kind[c["who"]] == "bot":
            continue
        age = max(0.0, (as_of - c["t"]).total_seconds() / DAY)
        weight = 0.5 ** (age / half_life_days)
        for sub in {subsystem_of(p) for p, _, _ in c["tracked"]}:
            weights[sub][c["who"]] += weight
            last[sub] = max(last.get(sub, c["t"]), c["t"])
            if age <= ACTIVE_DAYS:
                recent[sub].add(c["who"])
            authors[sub].add(c["who"])
    ordered = sorted(weights, key=lambda s: (-sum(weights[s].values()), s))
    every = [_owner_row(s, weights[s], last[s], recent[s], authors[s], ids, as_of) for s in ordered]
    rows = every[:top]
    rest = ordered[top:]
    if rest:
        folded: dict[int, float] = defaultdict(float)
        for s in rest:
            for who, w in weights[s].items():
                folded[who] += w
        rows.append(
            _owner_row(
                f"(other {len(rest)})",
                folded,
                max(last[s] for s in rest),
                set().union(*(recent[s] for s in rest)),
                set().union(*(authors[s] for s in rest)),
                ids,
                as_of,
            )
        )
    everything: dict[int, float] = defaultdict(float)
    for sub in weights.values():
        for who, w in sub.items():
            everything[who] += w
    repository = _owner_row(
        "(repository)",
        everything,
        max(last.values()) if last else None,
        set().union(*recent.values()) if recent else set(),
        set().union(*authors.values()) if authors else set(),
        ids,
        as_of,
    )
    return {
        "metric": OWNERSHIP_METRIC,
        "half_life_days": half_life_days,
        "stale_after_days": STALE_DAYS,
        "active_window_days": ACTIVE_DAYS,
        "subsystems": len(weights),
        "repository": repository,
        # counted over every subsystem, not only the rows shown
        "alerts": {
            "single_owner": sum(1 for r in every if "single-owner" in r["alerts"]),
            "stale": sum(1 for r in every if "stale" in r["alerts"]),
        },
        "rows": rows,
    }


def resolve_as_of(value) -> datetime:
    """``as_of`` as an aware datetime: a given ISO 8601 moment, or now."""
    if value is None:
        return datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"as-of must be an ISO 8601 date or time, not {value!r}") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def read_history(
    repo_path: str,
    *,
    history: str = "head",
    max_commits: int | None = DEFAULT_MAX_COMMITS,
    identity_map: dict | None = None,
    bots=(),
    max_commit_files: int = MAX_COMMIT_FILES,
) -> tuple[list[dict], Identities, dict]:
    """Walk a repository once: the commits the analyses read, their authors, and the counts."""
    text = read_numstat_log(repo_path, history=history, max_commits=max_commits)
    commits = parse_log(text)
    ids = Identities(commits, bots=bots, identity_map=identity_map)
    eligible, stats = _prepare(commits, ids, max_commit_files)
    stats["capped_at"] = max_commits
    return eligible, ids, stats


def hotspots(
    repo_path: str,
    *,
    history: str = "head",
    max_commits: int | None = DEFAULT_MAX_COMMITS,
    identity_map: dict | None = None,
    bots=(),
    as_of=None,
    max_commit_files: int = MAX_COMMIT_FILES,
) -> dict:
    """The four change-risk readings of one repository, from one walk of its history."""
    eligible, ids, stats = read_history(
        repo_path,
        history=history,
        max_commits=max_commits,
        identity_map=identity_map,
        bots=bots,
        max_commit_files=max_commit_files,
    )
    when = resolve_as_of(as_of)
    return {
        "schema_version": 1,
        "history": history,
        "as_of": when.isoformat(timespec="seconds"),
        "identity_basis": ids.basis,
        "commits": stats,
        "coupling": change_coupling(eligible),
        "rework_risk": rework_risk(eligible),
        "contributor_quality": contributor_quality(eligible, ids),
        "ownership_risk": ownership_risk(eligible, ids, as_of=when),
    }


def blast_radius(
    repo_path: str,
    paths,
    *,
    min_co: int = MIN_CO_CHANGES,
    min_coupling: float = MIN_COUPLING,
    max_commit_files: int = MAX_COMMIT_FILES,
    history: str = "head",
    max_commits: int | None = DEFAULT_MAX_COMMITS,
    identity_map: dict | None = None,
    bots=(),
) -> dict:
    """The files that change with the given files (globs allowed), ranked by coupling.

    Coupling here runs from the anchor out: ``co_changes / commits(anchor)``, the share of the
    anchor's commits that also change the other file. An anchor that matches no tracked file is
    reported as unknown rather than dropped.
    """
    eligible, ids, stats = read_history(
        repo_path,
        history=history,
        max_commits=max_commits,
        identity_map=identity_map,
        bots=bots,
        max_commit_files=max_commit_files,
    )
    commits_of, pairs = _pair_counts(eligible)
    tracked = sorted(commits_of)
    anchors = []
    for pattern in paths:
        matched = [p for p in tracked if p == pattern or fnmatch.fnmatchcase(p, pattern)]
        for path in matched:
            coupled = []
            for (a, b), co in pairs.items():
                if co < min_co or path not in (a, b):
                    continue
                other = b if a == path else a
                coupling = co / commits_of[path]
                if coupling >= min_coupling:
                    coupled.append(
                        {
                            "path": other,
                            "co_changes": co,
                            "coupling": _r4(coupling),
                            "reverse_coupling": _r4(co / commits_of[other]),
                            "commits": commits_of[other],
                            "role": role_of(other),
                        }
                    )
            coupled.sort(key=lambda r: (-r["coupling"], -r["co_changes"], r["path"]))
            anchors.append(
                {
                    "pattern": pattern,
                    "path": path,
                    "commits": commits_of[path],
                    "coupled": coupled,
                    "companions": {
                        "tests": [r["path"] for r in coupled if r["role"] == "test"],
                        "docs": [r["path"] for r in coupled if r["role"] == "doc"],
                    },
                }
            )
        if not matched:
            anchors.append(
                {
                    "pattern": pattern,
                    "path": None,
                    "commits": 0,
                    "coupled": [],
                    "companions": {"tests": [], "docs": []},
                }
            )
    return {
        "schema_version": 1,
        "history": history,
        "identity_basis": ids.basis,
        "metric": COUPLING_METRIC,
        "thresholds": {
            "min_co_changes": min_co,
            "min_coupling": min_coupling,
            "max_commit_files": max_commit_files,
        },
        "commits": stats,
        "anchors": anchors,
        "top_pairs": change_coupling(eligible, min_co=min_co, min_coupling=min_coupling)["pairs"]
        if not list(paths)
        else [],
    }
