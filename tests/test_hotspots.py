"""Change risk: coupling, rework, contributor quality and ownership (archaeology.hotspots).

The unit tests build commit lists by hand so every figure can be worked out on paper; the CLI
tests run both verbs on a real Git repository.
"""

import json
import os
import subprocess
from datetime import datetime, timedelta, timezone

import pytest
from click.testing import CliRunner

from archaeology import hotspots as hs
from archaeology.classifiers.work_kind import kind_of
from archaeology.cli import main

GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_COUNT": "1",
    "GIT_CONFIG_KEY_0": "core.hooksPath",
    "GIT_CONFIG_VALUE_0": os.devnull,
}
ADA = ("Ada Lovelace", "ada@example.invalid")
GRACE = ("Grace Hopper", "grace@example.invalid")


def T(days, hour=10):
    """A moment this many days after the epoch the fixtures use."""
    return datetime(2026, 1, 1, hour, tzinfo=timezone.utc) + timedelta(days=days)


def commit(sha, when, files, *, who=ADA, subject="feat: work", parents=1, co=(), generated=()):
    return {
        "sha": sha,
        "t": when,
        "name": who[0],
        "email": who[1],
        "parents": parents,
        "subject": subject,
        "kind": kind_of(subject),
        "files": list(files),
        "co": list(co),
        "generated_by": list(generated),
    }


def prepared(commits, **kwargs):
    ids = hs.Identities(commits, **kwargs)
    eligible, stats = hs._prepare(commits, ids, hs.MAX_COMMIT_FILES)
    return eligible, ids, stats


# ------------------------------------------------------------------ reading


def test_parse_log_reads_times_trailers_binary_files_and_kind():
    text = (
        "\x1eaaa\x1f1767225600\x1fAda\x1fada@example.invalid\x1f\x1ffix(core): repair\x1f"
        "Claude <noreply@anthropic.com>\x1dDev <dev@example.invalid>\x1fClaude Code\n"
        "3\t1\tsrc/core.py\n-\t-\tlogo.png\n\n"
        "\x1ebbb\x1f1767225660\x1fGrace\x1fgrace@example.invalid\x1faaa\x1fMerge branch 'x'\x1f\x1f\n"
    )
    commits = hs.parse_log(text)
    assert [c["sha"] for c in commits] == ["aaa", "bbb"]
    first, merge = commits
    assert first["t"] == datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert first["kind"] == "fix" and merge["kind"] == "other"
    assert first["co"] == [("Claude", "noreply@anthropic.com"), ("Dev", "dev@example.invalid")]
    assert first["generated_by"] == ["Claude Code"]
    assert first["files"] == [("src/core.py", 3, 1), ("logo.png", 0, 0)]  # binary counts as 0 lines
    assert (merge["parents"], merge["files"], merge["co"]) == (1, [], [])


def test_parse_log_skips_records_without_a_readable_time():
    assert hs.parse_log("\x1ebad\x1fsoon\x1fA\x1fa\x1f\x1fx\x1f\x1f\n") == []
    assert hs.parse_log("\x1ebad\x1f\x1fA\x1fa\x1f\x1fx\x1f\x1f\n1\t1\ta\n") == []


@pytest.mark.parametrize(
    "path",
    [
        "package-lock.json",
        "web/pnpm-lock.yaml",
        "yarn.lock",
        "uv.lock",
        "Cargo.lock",
        "poetry.lock",
        "devarch-constraints.txt",
        "app.min.js",
        "static/app.min.css",
        "static/app.js.map",
        "dist/app.js",
        "node_modules/x/index.js",
        "vendor/y/z.go",
    ],
)
def test_lockfiles_minified_assets_and_build_output_are_noise(path):
    assert hs.is_noise(path)


@pytest.mark.parametrize("path", ["src/app.py", "build.py", "docs/sum.md", "mappings.py"])
def test_source_is_not_noise(path):
    assert not hs.is_noise(path)


def test_roles_and_subsystems():
    assert hs.role_of("tests/test_app.py") == "test"
    assert hs.role_of("src/app.spec.ts") == "test"
    assert hs.role_of("docs/guide.md") == "doc"
    assert hs.role_of("src/app.py") == "source"
    assert hs.subsystem_of("src/deep/app.py") == "src"
    assert hs.subsystem_of("README.md") == "(root)"


# ------------------------------------------------------------------ coupling


def test_mega_commits_do_not_couple_and_are_counted():
    sweep = [(f"gen/{i}.txt", 1, 0) for i in range(51)]
    commits = [commit(f"s{i}", T(i), sweep + [("x.py", 1, 0), ("y.py", 1, 0)]) for i in range(4)]
    commits += [commit(f"n{i}", T(10 + i), [("x.py", 1, 0), ("y.py", 1, 0)]) for i in range(3)]
    eligible, _, stats = prepared(commits)
    assert (stats["mega_commits_excluded"], stats["considered"]) == (4, 3)
    result = hs.change_coupling(eligible)
    assert [(r["a"], r["b"], r["co_changes"], r["coupling"]) for r in result["pairs"]] == [
        ("x.py", "y.py", 3, 1.0)
    ]
    assert result["files"] == 2  # the 51 generated files never enter the counts


def test_the_sweep_threshold_is_the_raw_file_count():
    fifty = [(f"f{i}", 1, 0) for i in range(50)]
    commits = [commit("a", T(0), fifty), commit("b", T(1), fifty + [("one-more", 1, 0)])]
    eligible, _, stats = prepared(commits)
    assert (stats["mega_commits_excluded"], len(eligible)) == (1, 1)
    assert len(eligible[0]["tracked"]) == 50


def test_coupling_is_directional_and_thresholded():
    # x changes in 10 commits, y in 4 of them: y follows x 40% of the time, x follows y always.
    commits = [
        commit(f"x{i}", T(i), [("x.py", 1, 0)] + ([("y.py", 1, 0)] if i < 4 else []))
        for i in range(10)
    ]
    # p and q share 2 commits: below the co-change floor.
    commits += [commit(f"p{i}", T(20 + i), [("p.py", 1, 0), ("q.py", 1, 0)]) for i in range(2)]
    # u and v share 3 commits but each changes 10 times: 30% both ways, below the coupling floor.
    commits += [
        commit(f"u{i}", T(30 + i), [("u.py", 1, 0), ("v.py", 1, 0)] if i < 3 else [("u.py", 1, 0)])
        for i in range(10)
    ]
    commits += [commit(f"v{i}", T(50 + i), [("v.py", 1, 0)]) for i in range(7)]
    eligible, _, _ = prepared(commits)
    result = hs.change_coupling(eligible)
    assert result["pairs_total"] == 1
    (pair,) = result["pairs"]
    assert pair == {
        "a": "x.py",
        "b": "y.py",
        "co_changes": 4,
        "commits_a": 10,
        "commits_b": 4,
        "a_to_b": 0.4,
        "b_to_a": 1.0,
        "coupling": 1.0,
        "stronger": "b_to_a",
    }
    assert "directional" in result["metric"]
    # lowering both floors admits the weak pairs too
    loose = hs.change_coupling(eligible, min_co=2, min_coupling=0.3)
    assert {(r["a"], r["b"]) for r in loose["pairs"]} == {
        ("x.py", "y.py"),
        ("p.py", "q.py"),
        ("u.py", "v.py"),
    }


def test_lockfiles_never_couple():
    commits = [
        commit(
            f"c{i}", T(i), [("package.json", 1, 0), ("package-lock.json", 5, 5), ("app.py", 1, 0)]
        )
        for i in range(4)
    ]
    eligible, _, stats = prepared(commits)
    assert stats["noise_paths_excluded"] == 1
    result = hs.change_coupling(eligible)
    assert [(r["a"], r["b"]) for r in result["pairs"]] == [("app.py", "package.json")]


# ------------------------------------------------------------------ rework risk


def test_rework_risk_shows_every_input_and_leaves_lockfiles_out():
    files = [("src/app.py", 10, 10), ("package-lock.json", 400, 400)]
    commits = [
        commit("a", T(0), files, subject="feat: add"),
        commit("b", T(5), files, subject="fix: repair"),
        commit("c", T(10), files, subject="fix: repair again"),
    ]
    commits += [commit(f"l{i}", T(20 + i), [("package-lock.json", 100, 100)]) for i in range(9)]
    eligible, _, _ = prepared(commits)
    result = hs.rework_risk(eligible)
    assert result["sample_size"] == 1
    (row,) = result["files"]
    assert row == {
        "path": "src/app.py",
        "commits": 3,
        "lines_changed": 60,
        "fix_commits": 2,
        "fix_density": 0.6667,
        "rework_14d_commits": 2,  # the 5-day and the 10-day touch each follow one within 14 days
        "rework_14d_rate": 0.6667,
        "churn_norm": 1.0,
        "risk_score": round(1.0 * 2 / 3 * 2 / 3, 4),
        "role": "source",
    }
    assert result["axes"] == {
        "lines_changed": [0, 60],
        "fix_density": [0.0, 1.0],
        "rework_14d_rate": [0.0, 1.0],
    }


def test_rework_window_is_fourteen_days_inclusive():
    def touches(gaps):  # one commit per gap, each that many days after the one before
        when, out = T(0), []
        for i in range(len(gaps) + 1):
            out.append(commit(f"t{i}", when, [("f", 1, 0)]))
            when += timedelta(days=gaps[i]) if i < len(gaps) else timedelta(0)
        return out

    for gaps, expected in [([14], 1), ([15], 0), ([3, 3, 20, 14], 3)]:
        eligible, _, _ = prepared(touches(gaps))
        (row,) = hs.rework_risk(eligible)["files"]
        assert row["rework_14d_commits"] == expected, gaps


def test_rework_risk_ranks_by_score_then_churn_and_keeps_the_top_files():
    commits = []
    for i in range(6):
        commits.append(
            commit(f"big{i}", T(i), [("big.py", 100, 100)], subject="fix: b" if i else "feat: b")
        )
        commits.append(
            commit(f"small{i}", T(i), [("small.py", 1, 1)], subject="fix: s" if i else "feat: s")
        )
    eligible, _, _ = prepared(commits)
    result = hs.rework_risk(eligible, top=1)
    assert result["sample_size"] == 2 and len(result["files"]) == 1
    assert result["files"][0]["path"] == "big.py"  # same rates, more churn


def test_a_file_without_rework_scores_zero():
    eligible, _, _ = prepared([commit("a", T(0), [("once.py", 50, 50)], subject="fix: x")])
    (row,) = hs.rework_risk(eligible)["files"]
    assert (row["fix_density"], row["rework_14d_rate"], row["risk_score"]) == (1.0, 0.0, 0.0)


# ------------------------------------------------------------------ identities


def test_spellings_sharing_an_email_are_one_author():
    commits = [
        commit("a", T(0), [("x", 1, 0)], who=("Ada Lovelace", "ada@example.invalid")),
        commit("b", T(1), [("x", 1, 0)], who=("A. Lovelace", "Ada@Example.invalid")),
        commit("c", T(2), [("x", 1, 0)], who=("Someone", "noreply@github.com")),
        commit("d", T(3), [("x", 1, 0)], who=("Else", "noreply@github.com")),
    ]
    ids = hs.Identities(commits)
    assert ids.of("Ada Lovelace", "ada@example.invalid") == ids.of(
        "A. Lovelace", "Ada@Example.invalid"
    )
    assert ids.of("Someone", "noreply@github.com") != ids.of("Else", "noreply@github.com")
    assert len(ids.kind) == 3 and set(ids.kind.values()) == {"human"}
    assert ids.display[ids.of("A. Lovelace", "Ada@Example.invalid")] == "Ada Lovelace"
    assert ids.basis == "devarch"


def test_devarch_rules_classify_bot_accounts():
    commits = [
        commit(
            "a",
            T(0),
            [],
            who=("dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com"),
        ),
        commit("b", T(1), [], who=("github-actions", "actions@github.com")),
        commit("c", T(2), [], who=("Talbot", "talbot@example.invalid")),
        commit("d", T(3), [], who=("Builder", "builder-bot@example.invalid")),
    ]
    ids = hs.Identities(commits, bots=["builder*"])
    kinds = {ids.display[i]: ids.kind[i] for i in ids.kind}
    assert kinds == {
        "dependabot[bot]": "bot",
        "github-actions": "bot",
        "Talbot": "human",
        "Builder": "bot",  # --bot pattern
    }


def test_identity_map_folds_aliases_into_a_canonical_name_and_classifies():
    commits = [
        commit("a", T(0), [], who=("Alias One", "one@example.invalid")),
        commit("b", T(1), [], who=("Developer", "dev@example.invalid")),
        commit(
            "c",
            T(2),
            [],
            who=("Claude", "noreply@anthropic.com"),
            co=[("Claude", "noreply@anthropic.com")],
        ),
    ]
    ids = hs.Identities(
        commits,
        identity_map={
            "aliases": {"Alias One": "Developer", "one@example.invalid": "Developer"},
            "classes": {"dev@example.invalid": "human", "noreply@anthropic.com": "agent"},
            "agent_identities": [],
            "bot_identities": [],
        },
    )
    dev, claude = (
        ids.of("Developer", "dev@example.invalid"),
        ids.of("Claude", "noreply@anthropic.com"),
    )
    assert ids.of("Alias One", "one@example.invalid") == dev
    assert (ids.display[dev], ids.kind[dev]) == ("Developer", "human")
    assert (ids.display[claude], ids.kind[claude]) == ("Claude", "agent")
    assert ids.basis == "identity_map"


def test_identity_map_rejects_wrong_shapes():
    with pytest.raises(ValueError, match="aliases must be an object"):
        hs.Identities([], identity_map={"aliases": ["x"]})
    with pytest.raises(ValueError, match="agent_identities must be a list"):
        hs.Identities([], identity_map={"agent_identities": {"x": 1}})


def test_load_identity_map_reports_bad_files(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="not valid JSON"):
        hs.load_identity_map(bad)
    bad.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(ValueError, match="must be a JSON object"):
        hs.load_identity_map(bad)
    assert hs.load_identity_map(None) is None


# ------------------------------------------------------------------ contributor quality


CLAUDE = ("Claude", "noreply@anthropic.com")
BOT = ("dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com")
MAP = {"classes": {"noreply@anthropic.com": "agent", "ada@example.invalid": "human"}}


def test_people_agents_and_bots_are_compared_with_their_sample_sizes():
    commits = []
    # Ada: five commits, each touching a test; the first four are followed within 72h by a fix.
    for i in range(5):
        commits.append(
            commit(
                f"a{i}",
                T(0, 12) + timedelta(days=2 * i),
                [("src.py", 10, 10), ("tests/t.py", 1, 1)],
                co=[CLAUDE],
            )
        )
        commits.append(
            commit(
                f"f{i}",
                T(0, 18) + timedelta(days=2 * i),
                [("src.py", 2, 2)],
                subject="fix: follow-up",
            )
        )
    # Claude authors five small doc commits ten days apart, and co-authors Ada's.
    for i in range(5):
        commits.append(
            commit(
                f"c{i}",
                T(30 + 10 * i),
                [("README.md", 1, 0)],
                who=CLAUDE,
                generated=["Claude Code"],
            )
        )
    # The bot touches the guide an hour after Claude's first commit: that is not a follow-up.
    commits.append(
        commit(
            "bot",
            T(30, 11),
            [("README.md", 9, 9), ("package-lock.json", 9, 9)],
            who=BOT,
            subject="chore(deps): bump",
        )
    )
    eligible, ids, _ = prepared(commits, identity_map=MAP)
    result = hs.contributor_quality(eligible, ids, min_named=5)
    assert result["identities"] == {"people": 1, "agents": 1, "bots": 1}
    people = result["people"]  # Ada's five features and the five fixes that follow them
    assert (people["commits"], people["n"]) == (10, 10)
    # every feature is followed by its fix within 6h; the first four fixes by the next feature in 42h
    assert (people["rework_72h_commits"], people["rework_72h_rate"]) == (9, 0.9)
    assert (people["fix_72h_commits"], people["fix_72h_rate"]) == (5, 0.5)
    assert people["median_change_size"] == 13.0  # five 22-line and five 4-line commits
    assert (people["test_touch_commits"], people["test_touch_ratio"]) == (5, 0.5)
    assert people["agent_assisted"] == 5
    agents = result["agents"]
    assert (agents["commits"], agents["n"], agents["rework_72h_rate"]) == (5, 5, 0.0)
    assert (agents["fix_72h_rate"], agents["median_change_size"], agents["test_touch_ratio"]) == (
        0.0,
        1.0,
        0.0,
    )
    assert agents["co_authored"] == 5
    bots = result[
        "bots"
    ]  # the bot's touch of the guide was followed by Claude nine days later: too late
    assert (bots["commits"], bots["n"], bots["rework_72h_rate"]) == (1, 1, 0.0)
    (claude,) = result["named_agents"]
    assert claude["name"] == "Claude" and claude["commits"] == 5 and claude["co_authored"] == 5
    assert result["generated_by"] == [{"name": "Claude Code", "commits": 5}]


def test_rates_are_null_when_a_bucket_has_no_commits_to_score():
    eligible, ids, _ = prepared([commit("a", T(0), [("src.py", 1, 0)])], identity_map=MAP)
    result = hs.contributor_quality(eligible, ids)
    for empty in ("agents", "bots"):
        assert result[empty]["commits"] == 0 and result[empty]["n"] == 0
        for key in ("rework_72h_rate", "fix_72h_rate", "median_change_size", "test_touch_ratio"):
            assert result[empty][key] is None, key
    assert result["named_agents"] == [] and result["generated_by"] == []


def test_follow_ups_after_seventy_two_hours_do_not_count():
    commits = [
        commit("a", T(0), [("src.py", 1, 0)]),
        commit("b", T(3), [("src.py", 1, 0)]),  # exactly 72h later, same hour: counts
        commit("c", T(6, 12), [("src.py", 1, 0)]),  # 72h02m after b: does not
    ]
    eligible, ids, _ = prepared(commits)
    # b follows a within 72h; c follows b 2 minutes too late
    assert hs.contributor_quality(eligible, ids)["people"]["rework_72h_commits"] == 1


def test_a_commit_without_tracked_files_is_not_scored_for_rework():
    commits = [
        commit("empty", T(0), []),
        commit("lock", T(1), [("uv.lock", 5, 5)]),
        commit("a", T(2), [("src.py", 1, 0)]),
        commit("b", T(3), [("src.py", 1, 0)], subject="fix: x"),
    ]
    eligible, ids, _ = prepared(commits)
    row = hs.contributor_quality(eligible, ids)["people"]
    assert (row["commits"], row["n"]) == (4, 2)
    assert (row["rework_72h_commits"], row["fix_72h_commits"]) == (1, 1)
    assert row["median_change_size"] == 1.0  # 0, 10, 1, 1


def test_named_agents_need_enough_commits():
    commits = [commit(f"c{i}", T(i), [("README.md", 1, 0)], who=CLAUDE) for i in range(4)]
    eligible, ids, _ = prepared(commits, identity_map=MAP)
    assert hs.contributor_quality(eligible, ids, min_named=5)["named_agents"] == []
    assert len(hs.contributor_quality(eligible, ids, min_named=4)["named_agents"]) == 1


# ------------------------------------------------------------------ ownership


def test_ownership_decays_with_a_ninety_day_half_life():
    commits = [
        commit("old", T(0) - timedelta(days=90), [("src/a.py", 1, 0)]),
        commit("new", T(0), [("src/b.py", 1, 0)], who=GRACE),
    ]
    as_of = T(0)
    eligible, ids, _ = prepared(commits)
    result = hs.ownership_risk(eligible, ids, as_of=as_of)
    (src,) = result["rows"]
    assert src["subsystem"] == "src"
    assert src["weight"] == 1.5  # 0.5 ** (90 / 90) + 0.5 ** 0
    assert [(o["name"], o["share"]) for o in src["owners"]] == [
        ("Grace Hopper", 0.6667),
        ("Ada Lovelace", 0.3333),
    ]
    assert (src["top_owner"], src["top_share"], src["days_since_touch"]) == (
        "Grace Hopper",
        0.6667,
        0,
    )
    assert src["bus_factor"] == 1 and src["alerts"] == [
        "single-owner"
    ]  # one author holds two thirds
    assert (src["authors"], src["active_authors"]) == (2, 2)  # 90 days is inside the active year
    assert result["alerts"] == {"single_owner": 1, "stale": 0}


def test_stale_subsystems_are_flagged_after_ninety_days():
    for days, stale in ((90, False), (91, True), (400, True)):
        commits = [commit("a", T(0) - timedelta(days=days), [("legacy/a.py", 1, 0)])]
        eligible, ids, _ = prepared(commits)
        (row,) = hs.ownership_risk(eligible, ids, as_of=T(0))["rows"]
        assert row["days_since_touch"] == days
        assert ("stale" in row["alerts"]) is stale
        assert row["weight"] == round(0.5 ** (days / 90), 3)


def test_bus_factor_is_the_fewest_authors_holding_half_the_weight():
    def repo(shares):
        return [
            commit(f"c{i}", T(0), [("src/x.py", 1, 0)], who=who)
            for i, (who, n) in enumerate(shares)
            for _ in range(n)
        ]

    three = repo([(ADA, 5), (GRACE, 3), (("Lin", "lin@example.invalid"), 2)])
    eligible, ids, _ = prepared(three)
    (row,) = hs.ownership_risk(eligible, ids, as_of=T(0))["rows"]
    assert row["bus_factor"] == 1  # 5 of 10 is half
    split = repo([(ADA, 4), (GRACE, 3), (("Lin", "lin@example.invalid"), 3)])
    eligible, ids, _ = prepared(split)
    (row,) = hs.ownership_risk(eligible, ids, as_of=T(0))["rows"]
    assert row["bus_factor"] == 2 and row["alerts"] == []


def test_bots_merges_and_sweeps_hold_no_knowledge():
    commits = [
        commit("a", T(0), [("src/a.py", 1, 0)]),
        commit("bot", T(1), [("src/a.py", 50, 50)], who=BOT),
        commit("merge", T(2), [("src/a.py", 1, 0)], parents=2, who=GRACE),
        commit("sweep", T(3), [(f"src/{i}.py", 1, 0) for i in range(60)], who=GRACE),
    ]
    eligible, ids, _ = prepared(commits)
    (row,) = hs.ownership_risk(eligible, ids, as_of=T(0))["rows"]
    assert row["top_owner"] == "Ada Lovelace" and row["top_share"] == 1.0
    assert row["authors"] == 1 and row["alerts"] == ["single-owner"]


def test_subsystems_are_capped_and_the_rest_folded_into_one_row():
    commits = [commit(f"c{i}", T(i), [(f"mod{i}/x.py", 1, 0)]) for i in range(15)]
    eligible, ids, _ = prepared(commits)
    result = hs.ownership_risk(eligible, ids, as_of=T(20), top=10)
    assert result["subsystems"] == 15
    assert [r["subsystem"] for r in result["rows"]][-1] == "(other 5)"
    assert result["rows"][-1]["authors"] == 1 and result["rows"][-1]["weight"] > 0
    assert result["alerts"]["single_owner"] == 15  # every subsystem, shown or folded
    assert result["repository"]["subsystem"] == "(repository)"


def test_an_empty_history_has_no_owners():
    result = hs.ownership_risk([], hs.Identities([]), as_of=T(0))
    assert result["rows"] == [] and result["subsystems"] == 0
    assert result["repository"]["bus_factor"] == 0 and result["repository"]["alerts"] == []
    assert hs.rework_risk([])["files"] == [] and hs.change_coupling([])["pairs"] == []


def test_resolve_as_of_accepts_iso_and_rejects_the_rest():
    assert hs.resolve_as_of("2026-04-01") == datetime(2026, 4, 1, tzinfo=timezone.utc)
    assert hs.resolve_as_of("2026-04-01T12:30:00Z") == datetime(
        2026, 4, 1, 12, 30, tzinfo=timezone.utc
    )
    with pytest.raises(ValueError, match="ISO 8601"):
        hs.resolve_as_of("yesterday")


# ------------------------------------------------------------------ the verbs on a real repository


def git(repo, *args, date="2026-03-01T10:00:00Z", who=ADA):
    env = {
        **os.environ,
        **GIT_ENV,
        "GIT_AUTHOR_NAME": who[0],
        "GIT_AUTHOR_EMAIL": who[1],
        "GIT_COMMITTER_NAME": who[0],
        "GIT_COMMITTER_EMAIL": who[1],
        "GIT_AUTHOR_DATE": date,
        "GIT_COMMITTER_DATE": date,
    }
    return subprocess.check_output(["git", "-C", str(repo), *args], env=env, text=True).strip()


def write(repo, **files):
    for path, text in files.items():
        target = repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path):
    """Five feature commits that always move app.py with its test and guide, then three fixes."""
    folder = tmp_path / "repo"
    folder.mkdir()
    git(folder, "init", "-q")
    git(folder, "config", "gc.auto", "0")
    for i in range(5):
        write(
            folder,
            **{"src/app.py": f"v{i}\n", "tests/test_app.py": f"t{i}\n", "docs/guide.md": f"d{i}\n"},
        )
        git(folder, "add", "-A")
        git(folder, "commit", "-q", "-m", f"feat: change {i}", date=f"2026-03-0{i + 1}T10:00:00Z")
    for i in range(3):
        write(folder, **{"src/app.py": f"x{i}\n", "src/core.py": f"c{i}\n"})
        git(folder, "add", "-A")
        git(
            folder,
            "commit",
            "-q",
            "-m",
            f"fix: repair {i}",
            date=f"2026-03-1{i + 1}T10:00:00Z",
            who=GRACE,
        )
    return folder


def run(*args):
    return CliRunner().invoke(main, list(args))


def test_blast_radius_json_ranks_coupled_files_with_test_and_doc_companions(repo):
    result = run("blast-radius", "--repo", str(repo), "src/app.py", "--json")
    assert result.exit_code == 0, result.output
    doc = json.loads(result.output)
    (anchor,) = doc["anchors"]
    assert (anchor["path"], anchor["commits"]) == ("src/app.py", 8)
    assert [(r["path"], r["co_changes"], r["coupling"]) for r in anchor["coupled"]] == [
        ("docs/guide.md", 5, 0.625),  # 5 of app.py's 8 commits also move the guide
        ("tests/test_app.py", 5, 0.625),
    ]
    assert [r["role"] for r in anchor["coupled"]] == ["doc", "test"]
    assert anchor["companions"] == {"tests": ["tests/test_app.py"], "docs": ["docs/guide.md"]}
    assert doc["thresholds"] == {"min_co_changes": 3, "min_coupling": 0.4, "max_commit_files": 50}
    assert doc["commits"]["considered"] == 8 and "directional" in doc["metric"]
    # src/core.py shares only three commits with app.py: 3 / 8 is under 40% from this side.
    assert "src/core.py" not in [r["path"] for r in anchor["coupled"]]


def test_blast_radius_prints_a_readable_table_by_default(repo):
    result = run("blast-radius", "--repo", str(repo), "src/core.py")
    assert result.exit_code == 0, result.output
    assert "src/core.py  (3 commits)" in result.output
    assert "  100%  3x  src/app.py  (source)" in result.output  # every core.py commit moved app.py


def test_blast_radius_globs_thresholds_and_unknown_paths(repo):
    result = run(
        "blast-radius",
        "--repo",
        str(repo),
        "tests/*",
        "docs/guide.md",
        "nope/*.py",
        "--min-coupling",
        "0.9",
        "--json",
    )
    assert result.exit_code == 0, result.output
    doc = json.loads(result.output)
    assert [a["pattern"] for a in doc["anchors"]] == ["tests/*", "docs/guide.md", "nope/*.py"]
    assert doc["anchors"][0]["path"] == "tests/test_app.py"
    assert [r["path"] for r in doc["anchors"][0]["coupled"]] == ["docs/guide.md", "src/app.py"]
    assert doc["anchors"][1]["coupled"][0]["path"] == "src/app.py"
    assert doc["anchors"][1]["coupled"][0]["reverse_coupling"] == 0.625
    unknown = doc["anchors"][2]
    assert (unknown["path"], unknown["coupled"]) == (None, [])
    text = run("blast-radius", "--repo", str(repo), "nope/*.py").output
    assert "No tracked file matches 'nope/*.py'." in text


def test_blast_radius_without_paths_lists_the_strongest_pairs(repo):
    doc = json.loads(run("blast-radius", "--repo", str(repo), "--json").output)
    assert doc["anchors"] == [] and doc["top_pairs"]
    assert [(r["a"], r["b"]) for r in doc["top_pairs"][:1]] == [("docs/guide.md", "src/app.py")]


def test_blast_radius_leaves_sweeps_and_lockfiles_out(tmp_path):
    folder = tmp_path / "sweeps"
    folder.mkdir()
    git(folder, "init", "-q")
    git(folder, "config", "gc.auto", "0")
    for i in range(3):
        write(
            folder,
            **{f"gen/{j}.txt": f"{i}\n" for j in range(60)},
            **{"package-lock.json": "{}\n", "app.py": f"{i}\n"},
        )
        git(folder, "add", "-A")
        git(folder, "commit", "-q", "-m", f"chore: sweep {i}", date=f"2026-03-0{i + 1}T10:00:00Z")
    for i in range(3):
        write(folder, **{"app.py": f"{i}\n", "helper.py": f"{i}\n"})
        git(folder, "add", "-A")
        git(folder, "commit", "-q", "-m", f"feat: pair {i}", date=f"2026-04-0{i + 1}T10:00:00Z")
    doc = json.loads(run("blast-radius", "--repo", str(folder), "app.py", "--json").output)
    assert doc["commits"] == {
        "read": 6,
        "merges": 0,
        "mega_commits_excluded": 3,
        "considered": 3,
        "noise_paths_excluded": 1,
        "max_commit_files": 50,
        "capped_at": 20000,
    }
    assert [r["path"] for r in doc["anchors"][0]["coupled"]] == ["helper.py"]
    # a higher sweep ceiling reads the sweeps back in, and package-lock.json stays noise
    wider = json.loads(
        run(
            "blast-radius", "--repo", str(folder), "app.py", "--max-commit-files", "100", "--json"
        ).output
    )
    assert wider["commits"]["mega_commits_excluded"] == 0
    assert "package-lock.json" not in [r["path"] for r in wider["anchors"][0]["coupled"]]


def test_a_path_starting_with_a_dash_needs_the_separator(repo):
    write(repo, **{"-weird.py": "x\n", "app.py": "y\n"})
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "feat: odd names", date="2026-05-01T10:00:00Z")
    for i in range(2):
        write(repo, **{"-weird.py": f"z{i}\n", "app.py": f"w{i}\n"})
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", f"feat: odd again {i}", date=f"2026-05-0{2 + i}T10:00:00Z")
    doc = json.loads(run("blast-radius", "--repo", str(repo), "--json", "--", "-weird.py").output)
    assert [a["path"] for a in doc["anchors"]] == ["-weird.py"]
    assert [r["path"] for r in doc["anchors"][0]["coupled"]] == ["app.py"]


def test_hotspots_json_carries_bounded_sections_and_an_identity_map(repo, tmp_path):
    write(repo, **{"src/app.py": "agent\n"})
    git(repo, "add", "-A")
    git(
        repo,
        "commit",
        "-q",
        "-m",
        "feat: agent work\n\nCo-authored-by: Claude <noreply@anthropic.com>\nGenerated-By: Claude Code",
        date="2026-03-20T10:00:00Z",
    )
    identity_map = tmp_path / "identity_map.json"
    identity_map.write_text(
        json.dumps(
            {
                "aliases": {"Grace Hopper": "Grace"},
                "classes": {
                    "noreply@anthropic.com": "agent",
                    "ada@example.invalid": "human",
                    "grace@example.invalid": "human",
                },
            }
        ),
        encoding="utf-8",
    )
    result = run(
        "hotspots",
        "--repo",
        str(repo),
        "--json",
        "--as-of",
        "2026-04-01T00:00:00Z",
        "--identity-map",
        str(identity_map),
    )
    assert result.exit_code == 0, result.output
    doc = json.loads(result.output)
    assert list(doc) == [
        "schema_version",
        "history",
        "as_of",
        "identity_basis",
        "commits",
        "coupling",
        "rework_risk",
        "contributor_quality",
        "ownership_risk",
    ]
    assert doc["identity_basis"] == "identity_map" and doc["as_of"] == "2026-04-01T00:00:00+00:00"
    assert len(doc["coupling"]["pairs"]) <= 20 and len(doc["rework_risk"]["files"]) <= 10
    assert (
        len(doc["ownership_risk"]["rows"]) <= 13
        and len(doc["contributor_quality"]["named_agents"]) <= 8
    )
    quality = doc["contributor_quality"]
    assert quality["identities"] == {"people": 2, "agents": 1, "bots": 0}
    # the four features followed by another, the two fixes followed by another: the rest had 72h of peace
    assert (quality["people"]["commits"], quality["people"]["rework_72h_commits"]) == (9, 6)
    assert quality["people"]["agent_assisted"] == 1
    assert (
        quality["agents"]["commits"] == 0 and quality["agents"]["n"] == 0
    )  # Claude only co-authored
    assert quality["agents"]["rework_72h_rate"] is None
    assert quality["generated_by"] == [{"name": "Claude Code", "commits": 1}]
    owners = doc["ownership_risk"]["repository"]["owners"]
    assert [o["name"] for o in owners] == [
        "Ada Lovelace",
        "Grace",
    ]  # the alias became the display name
    risk = doc["rework_risk"]["files"][0]
    assert risk["path"] == "src/app.py" and risk["commits"] == 9 and 0 < risk["risk_score"] < 1
    assert doc["coupling"]["pairs"][0]["co_changes"] == 5


def test_hotspots_reads_only_the_requested_history(repo):
    git(repo, "checkout", "-q", "-b", "side", "HEAD~2")
    write(repo, **{"side.py": "s\n"})
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "feat: side", date="2026-03-30T10:00:00Z")
    head = json.loads(run("hotspots", "--repo", str(repo), "--json").output)
    every = json.loads(run("hotspots", "--repo", str(repo), "--history", "all", "--json").output)
    assert head["history"] == "head" and every["history"] == "all"
    assert (head["commits"]["read"], every["commits"]["read"]) == (7, 9)  # side branched two back
    recent = json.loads(run("hotspots", "--repo", str(repo), "--max-commits", "3", "--json").output)
    assert recent["commits"]["read"] == 3 and recent["commits"]["capped_at"] == 3


def test_hotspots_is_deterministic_for_a_fixed_as_of(repo):
    args = ("hotspots", "--repo", str(repo), "--json", "--as-of", "2026-06-01T00:00:00Z")
    assert run(*args).output == run(*args).output


def test_hotspots_prints_a_readable_summary_by_default(repo):
    result = run("hotspots", "--repo", str(repo), "--as-of", "2026-04-01T00:00:00Z")
    assert result.exit_code == 0, result.output
    assert "8 commits considered; 0 merges and 0 sweeps left out" in result.output
    assert "Identity basis: devarch." in result.output
    assert (
        "People: n=8" in result.output
        and "Agents: no commits with tracked files (n=0)." in result.output
    )
    assert "Ownership: bus factor" in result.output


def test_the_verbs_refuse_what_is_not_a_repository(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    for verb in ("blast-radius", "hotspots"):
        result = run(verb, "--repo", str(plain))
        assert result.exit_code != 0 and "Not a git repository" in result.output
        result = run(verb, "--repo", str(tmp_path / "missing"))
        assert result.exit_code != 0 and "Repository not found" in result.output
    assert run("blast-radius", str(plain)).exit_code != 0  # --repo is required
    assert run("hotspots", "--repo", str(plain), "--history", "everything").exit_code != 0
    assert run("hotspots", "--repo", str(plain), "--as-of", "soon").exit_code != 0


def test_an_unreadable_identity_map_is_a_clear_error(repo, tmp_path):
    bad = tmp_path / "map.json"
    bad.write_text("{oops", encoding="utf-8")
    result = run("hotspots", "--repo", str(repo), "--identity-map", str(bad))
    assert result.exit_code != 0 and "not valid JSON" in result.output
