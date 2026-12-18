"""Packaging regression tests: upgrades must never clobber user state.

Dec 18, 2026: the user installed the question-vs-command build over the top
and the installer overwrote his installed lumin_context/ files with the
shipped defaults, wiping the personal IDENTITY.md/USER.md he had dropped
in. The personal-question lane routed correctly, but the facts were
gone. Root cause: installer/lumin.iss packed lumin_context\\* (and the
runtime-rewritten connectors.json / external_mcp_servers.json) with a
plain ignoreversion flag, so every upgrade replaced the user's copies.

The fix ships those defaults with Inno's onlyifdoesntexist flag: a
fresh install still receives the defaults, an upgrade leaves every
existing user file byte-untouched. These tests pin that protection,
the fresh-install path, and the one deliberate exception: dist/ must
still be replaced on upgrade so the shipped web page updates.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8", errors="ignore")


def _files_entry(iss, needle):
    """Return the [Files] Source line containing needle."""
    for line in iss.splitlines():
        stripped = line.strip()
        if stripped.startswith("Source:") and needle in stripped:
            return stripped
    raise AssertionError(f"no [Files] entry found for {needle}")


def test_lumin_context_never_overwritten_on_upgrade():
    iss = _read("installer/lumin.iss")
    entry = _files_entry(iss, "lumin_context")
    assert "onlyifdoesntexist" in entry


def test_lumin_context_defaults_still_ship():
    iss = _read("installer/lumin.iss")
    entry = _files_entry(iss, "lumin_context")
    # Fresh installs still receive the full default set.
    assert 'Source: "..\\lumin_context\\*"' in entry
    assert 'DestDir: "{app}\\lumin_context"' in entry
    for name in ("IDENTITY.md", "USER.md", "MEMORY.md", "RULES.md"):
        assert (ROOT / "lumin_context" / name).is_file(), (
            f"shipped default lumin_context/{name} missing"
        )


def test_runtime_written_root_configs_protected():
    iss = _read("installer/lumin.iss")
    # The app rewrites both files at runtime (connectors/registry.py and
    # tools/mcp_client.py save them), so their shipped defaults are
    # install-only-if-missing too.
    for name in ("connectors.json", "external_mcp_servers.json"):
        entry = _files_entry(iss, f"..\\{name}")
        assert "onlyifdoesntexist" in entry, f"{name} is not protected"


def test_user_state_files_are_not_shipped_at_all():
    iss = _read("installer/lumin.iss")
    # These live only on the user's machine (created and owned by the
    # app at runtime); the installer must never carry a copy that could
    # land on top of them.
    for name in ("agent_config.json", "agent_memory.json",
                 "router_learning.json"):
        assert f'Source: "..\\{name}"' not in iss


def test_dist_still_updates_on_upgrade():
    iss = _read("installer/lumin.iss")
    # The deliberate exception: the shipped web page MUST replace the old
    # one on upgrade, so its entry keeps no existence protection and the
    # stale-dist delete stays in place.
    entry = _files_entry(iss, "..\\dist\\*")
    assert "onlyifdoesntexist" not in entry
    assert "[InstallDelete]" in iss
    assert 'Type: filesandordirs; Name: "{app}\\dist"' in iss
