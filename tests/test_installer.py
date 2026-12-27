"""Real WeiDU 249 synthetic fake-game installer, reinstall, uninstall, and release archive tests."""
from __future__ import annotations

import importlib.util
import shutil
import struct
import subprocess
import zipfile
from pathlib import Path

import pytest

from conftest import MOD_DIR, MOD_FOLDER, ROOT, SOURCE

TP2 = f"{MOD_FOLDER}/setup-{MOD_FOLDER}.tp2"
RTYPE_2DA = 0x3F4


def _build_minimal_tlk() -> bytes:
    header = struct.pack("<4s4sHII", b"TLK ", b"V1  ", 0, 1, 0x12 + 26)
    entry = struct.pack("<H8sIIIIII", 0, b"", 0, 0, 0, 0, 0, 0)
    return header + entry


def _write_fake_key(game_root: Path, *, is_iwdee: bool = True) -> None:
    bif_rel = "data/test.bif"
    bif_path = game_root / "data" / "test.bif"
    bif_path.parent.mkdir(parents=True, exist_ok=True)
    res_name = "HOWPARTY" if is_iwdee else "BG2ONLY"
    payload = b"2DA V1.0\r\nDEFAULT\r\n"
    tbl_off = 0x14
    var_entry = struct.pack("<IIIHH", 0, tbl_off + 16, len(payload), RTYPE_2DA, 0)
    bif_hdr = struct.pack("<4s4sIII", b"BIFF", b"V1  ", 1, 0, tbl_off)
    bif_bytes = bif_hdr + var_entry + payload
    bif_path.write_bytes(bif_bytes)

    bif_name_bytes = bif_rel.encode("ascii") + b"\0"
    bif_off = 0x18
    res_off = bif_off + 12 + len(bif_name_bytes)
    key_hdr = struct.pack("<4s4sIIII", b"KEY ", b"V1  ", 1, 1, bif_off, res_off)
    bif_entry = struct.pack("<IIHH", len(bif_bytes), bif_off + 12, len(bif_name_bytes), 1)
    res_entry = struct.pack("<8sHI", res_name.encode("ascii").ljust(8, b"\0"), RTYPE_2DA, 0)
    (game_root / "chitin.key").write_bytes(key_hdr + bif_entry + bif_name_bytes + res_entry)


def prepare_fake_game(tmp_path: Path, *, eeex: bool = True, existing_payload: bytes | None = None, is_iwdee: bool = True) -> dict[Path, bytes]:
    (tmp_path / "override").mkdir(parents=True, exist_ok=True)
    (tmp_path / "lang" / "en_us").mkdir(parents=True, exist_ok=True)
    tlk = _build_minimal_tlk()
    (tmp_path / "dialog.tlk").write_bytes(tlk)
    (tmp_path / "lang" / "en_us" / "dialog.tlk").write_bytes(tlk)
    _write_fake_key(tmp_path, is_iwdee=is_iwdee)

    shutil.copytree(MOD_DIR, tmp_path / MOD_FOLDER)

    if eeex:
        (tmp_path / "override" / "M___EEex.lua").write_text("-- EEex 1.3.1 bootstrap\n", encoding="utf-8")
    if existing_payload is not None:
        (tmp_path / "override" / "M_CIPDLG.lua").write_bytes(existing_payload)

    # Arbitrary pre-existing mod / player edits (including cdtweaks 1290 style override DLG): never touched.
    (tmp_path / "override" / "DARUNDEL.DLG").write_bytes(b"DLG V1.0 cdtweaks 1290 Protagonist fixture\0")
    (tmp_path / "override" / "hand_edit.spl").write_bytes(b"custom spell\0\xff")

    preserved: dict[Path, bytes] = {}
    for p in (
        Path("dialog.tlk"),
        Path("chitin.key"),
        Path("override/DARUNDEL.DLG"),
        Path("override/hand_edit.spl"),
    ):
        preserved[p] = (tmp_path / p).read_bytes()
    if eeex:
        preserved[Path("override/M___EEex.lua")] = (tmp_path / "override" / "M___EEex.lua").read_bytes()
    return preserved


def invoke_weidu(weidu: Path, folder: Path, *args: str, expect_ok: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [
            str(weidu), "--noautoupdate", "--no-auto-tp2", "--no-exit-pause",
            "--use-lang", "en_us", "--log", "test.debug", *args,
        ],
        cwd=folder,
        input="",
        capture_output=True,
        text=True,
        errors="replace",
        timeout=30,
    )
    output = result.stdout + result.stderr
    if expect_ok:
        assert result.returncode == 0, output
        assert "ERROR" not in output and "WARNING" not in output, output
    return result


def active_rows(folder: Path) -> list[str]:
    log_file = folder / "weidu.log"
    if not log_file.is_file():
        return []
    return [line for line in log_file.read_text(encoding="utf-8").splitlines() if line.lstrip().startswith("~")]


def test_weidu_parse_check(weidu: Path, tmp_path: Path) -> None:
    prepare_fake_game(tmp_path)
    res = invoke_weidu(weidu, tmp_path, "--parse-check", "TP2", TP2)
    assert "24900" in (res.stdout + res.stderr)


@pytest.mark.parametrize("existing", (None, b"-- older M_CIPDLG.lua\n", b"arbitrary binary\0\xff"))
def test_install_reinstall_uninstall_preserves_game_files(weidu: Path, tmp_path: Path, existing: bytes | None) -> None:
    preserved = prepare_fake_game(tmp_path, eeex=True, existing_payload=existing)
    for _ in range(2):
        invoke_weidu(weidu, tmp_path, TP2, "--force-install-list", "0")
        assert (tmp_path / "override" / "M_CIPDLG.lua").read_bytes() == SOURCE.read_bytes()
        rows = active_rows(tmp_path)
        assert len(rows) == 1 and "#0 #0" in rows[0] and "v0.2.0" in rows[0]
        for rel, data in preserved.items():
            assert (tmp_path / rel).read_bytes() == data

    invoke_weidu(weidu, tmp_path, TP2, "--force-uninstall-list", "0")
    assert not active_rows(tmp_path)
    dst = tmp_path / "override" / "M_CIPDLG.lua"
    if existing is None:
        assert not dst.exists()
    else:
        assert dst.read_bytes() == existing
    for rel, data in preserved.items():
        assert (tmp_path / rel).read_bytes() == data


def test_missing_eeex_installs_as_logged_noop_and_enables_on_reinstall(weidu: Path, tmp_path: Path) -> None:
    preserved = prepare_fake_game(tmp_path, eeex=False)
    res = invoke_weidu(weidu, tmp_path, TP2, "--force-install-list", "0")
    output = res.stdout + res.stderr
    assert output.count("Chriz IWD Party Dialog: inactive; EEex is required.") == 1
    assert not (tmp_path / "override" / "M_CIPDLG.lua").exists()
    assert len(active_rows(tmp_path)) == 1
    for rel, data in preserved.items():
        assert (tmp_path / rel).read_bytes() == data

    (tmp_path / "override" / "M___EEex.lua").write_text("-- EEex added later\n", encoding="utf-8")
    invoke_weidu(weidu, tmp_path, TP2, "--force-install-list", "0")
    assert (tmp_path / "override" / "M_CIPDLG.lua").read_bytes() == SOURCE.read_bytes()


def test_non_iwdee_game_is_skipped_by_require_predicate(weidu: Path, tmp_path: Path) -> None:
    prepare_fake_game(tmp_path, eeex=True, is_iwdee=False)
    res = invoke_weidu(weidu, tmp_path, TP2, "--force-install-list", "0", expect_ok=False)
    output = res.stdout + res.stderr
    assert "This mod requires Icewind Dale: Enhanced Edition" in output
    assert not (tmp_path / "override" / "M_CIPDLG.lua").exists()


def test_build_release_archive_is_reproducible_and_installable(weidu: Path, tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("build_release", ROOT / "tools" / "build_release.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    out1, out2 = tmp_path / "out1", tmp_path / "out2"
    zip1, sha1 = mod.build_release("0.2.0", weidu, out1)
    zip2, _ = mod.build_release("v0.2.0", weidu, out2)
    assert zip1.read_bytes() == zip2.read_bytes()
    assert sha1.read_text(encoding="utf-8").endswith(f"  {MOD_FOLDER}-v0.2.0.zip\n")

    game = tmp_path / "game"
    prepare_fake_game(game, eeex=True)
    shutil.rmtree(game / MOD_FOLDER)
    with zipfile.ZipFile(zip1) as zf:
        zf.extractall(game)

    setup_exe = game / f"setup-{MOD_FOLDER}.exe"
    result = subprocess.run(
        [
            str(setup_exe), "--noautoupdate", "--no-exit-pause",
            "--use-lang", "en_us", "--log", "release.debug", "--force-install-list", "0",
        ],
        cwd=game,
        input="",
        capture_output=True,
        text=True,
        errors="replace",
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (game / "override" / "M_CIPDLG.lua").read_bytes() == SOURCE.read_bytes()
