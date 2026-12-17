"""Packaging regression tests: the shipped web page.

Dec 17, 2026: upgrades kept serving the first web page the machine ever
built, because the installer never packed dist/ and nothing replaced the
stale folder. The fix ships the exact prebuilt dist/, deletes any old
dist/ on install, commits dist/ to the repo, and stops post-install from
rebuilding over the shipped bundle. These tests pin all four pieces.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8", errors="ignore")


def test_installer_packs_shipped_dist():
    iss = _read("installer/lumin.iss")
    assert 'Source: "..\\dist\\*"' in iss
    assert 'DestDir: "{app}\\dist"' in iss


def test_installer_deletes_stale_dist_first():
    iss = _read("installer/lumin.iss")
    assert "[InstallDelete]" in iss
    assert 'Type: filesandordirs; Name: "{app}\\dist"' in iss
    # The delete must be declared before the files are laid down.
    assert iss.index("[InstallDelete]") < iss.index('Source: "..\\dist\\*"')


def test_dist_is_not_gitignored():
    lines = [ln.strip() for ln in _read(".gitignore").splitlines()]
    assert "dist/" not in lines
    assert "dist" not in lines


def test_post_install_keeps_shipped_bundle():
    bat = _read("installer/post_install.bat")
    # The shipped-bundle check comes before any rebuild.
    shipped = bat.index('if exist "%PROJ%\\dist\\index.html"')
    rebuild = bat.index("run build")
    assert shipped < rebuild


def test_shipped_dist_is_complete_and_current():
    index = ROOT / "dist" / "index.html"
    assert index.is_file(), "dist/index.html missing - run npm run build"
    html = index.read_text(encoding="utf-8", errors="ignore")
    assets = re.findall(r'(?:src|href)="/?(assets/[^"]+)"', html)
    assert assets, "dist/index.html references no assets"
    for asset in assets:
        assert (ROOT / "dist" / asset).is_file(), f"missing dist/{asset}"
    js = "".join(
        (ROOT / "dist" / a).read_text(encoding="utf-8", errors="ignore")
        for a in assets
        if a.endswith(".js")
    )
    # The recording bar ships; the old red-line layout does not.
    assert "Listening..." in js
    assert "tap the mic to stop" not in js
