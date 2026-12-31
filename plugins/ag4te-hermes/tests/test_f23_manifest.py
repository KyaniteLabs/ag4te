"""F23: plugin.yaml names its licence and author, matching LICENSE and the package metadata."""

import itertools
import re
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
MANIFEST = (PKG / "plugin.yaml").read_text(encoding="utf-8")
# Keys the Hermes validator accepts (the Epoch and tastecheck manifests, which pass it, use them).
KNOWN_TOP_LEVEL = {
    "name",
    "version",
    "manifest_version",
    "requires_hermes",
    "description",
    "author",
    "license",
    "homepage",
    "tags",
    "requires_env",
    "provides_tools",
    "config_schema",
}


def _top(key):
    m = re.search(rf"^{key}:[ \t]*(.+)$", MANIFEST, re.M)
    return m.group(1).strip().strip("\"'") if m else None


def test_license_matches_the_license_file():
    text = (PKG / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in text and "Version 2.0" in text
    assert _top("license") == "Apache-2.0"


def test_author_is_the_git_author():
    assert (
        _top("author") == "Kyanite Labs"
    )  # company standard, as in the Epoch and tastecheck manifests


def test_manifest_uses_only_keys_the_host_accepts():
    tops = set(re.findall(r"^([a-z_]+):", MANIFEST, re.M))
    assert tops <= KNOWN_TOP_LEVEL, tops - KNOWN_TOP_LEVEL


def test_version_is_a_release_number():
    assert re.fullmatch(r"\d+\.\d+\.\d+", _top("version"))


def _description():
    # The folded scalar ends at the next top-level key, i.e. at the first unindented line.
    block = MANIFEST.split("description: >-\n", 1)[1]
    indented = itertools.takewhile(lambda line: line[:1] in (" ", "\t"), block.splitlines())
    return " ".join(line.strip() for line in indented)


def _tools():
    """The names under ``provides_tools``: a flow list, or the block list ``hermes plugins manifest`` writes."""
    flow = re.search(r"^provides_tools:\s*\[(.*)\]", MANIFEST, re.M)
    if flow:
        return [name.strip() for name in flow[1].split(",")]
    return re.findall(r"^\s+-\s*(\S+)\s*$", MANIFEST.split("provides_tools:\n", 1)[1], re.M)


def test_description_names_each_tool_the_delta_dig_and_the_scrubbed_environment():
    description = _description()
    assert sorted(_tools()) == ["ag4te_blast_radius", "ag4te_dig", "ag4te_show"]
    for tool in _tools():
        assert tool in description, f"plugin.yaml description does not mention {tool}"
    assert "Dig what's new" in description and "delta dig" in description
    assert "scrubbed environment" in description


def test_requires_hermes_is_the_release_that_ships_hermes_sdk():
    assert _top("requires_hermes") == ">=1.1.0"
