from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

if extra_libs := os.environ.get("CIPDLG_PYLIBS"):
    if Path(extra_libs).is_dir() and extra_libs not in sys.path:
        sys.path.insert(0, extra_libs)

import pytest

ROOT = Path(__file__).resolve().parents[1]
MOD_FOLDER = "chriz-iwd-party-dialog"
MOD_DIR = ROOT / MOD_FOLDER
SOURCE = MOD_DIR / "lua" / "M_CIPDLG.lua"

DEFAULT_WEIDU_CANDIDATES = (
    ROOT.parent / "chriz-bg-rebalance" / "weidu.exe",
    ROOT / "weidu.exe",
)
IWD_CLEAN_DIR = Path(os.environ["IWD_CLEAN_DIR"]) if os.environ.get("IWD_CLEAN_DIR") else None
IWD_MODDED_DIR = Path(os.environ["IWD_MODDED_DIR"]) if os.environ.get("IWD_MODDED_DIR") else None


def find_weidu_exe() -> Path:
    configured = os.environ.get("WEIDU_EXE") or os.environ.get("BGSE_WEIDU") or shutil.which("weidu")
    if configured and Path(configured).is_file():
        return Path(configured)
    for candidate in DEFAULT_WEIDU_CANDIDATES:
        if candidate.is_file():
            return candidate
    pytest.skip("set WEIDU_EXE to a local WeiDU 249 executable")


@pytest.fixture(scope="session")
def weidu(tmp_path_factory) -> Path:
    src = find_weidu_exe()
    tools = tmp_path_factory.mktemp("tools")
    assert tools.resolve().is_relative_to(ROOT)
    target = tools / ("weidu.exe" if os.name == "nt" else "weidu")
    shutil.copy2(src, target)
    return target
