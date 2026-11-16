"""Offline Lua 5.2 + LuaJIT 2.1 PE validation, byte guards, rollback checks, and read-only real exe verification."""
from __future__ import annotations

import struct
from pathlib import Path

import pytest
from lupa import lua52, luajit21

from conftest import IWD_CLEAN_DIR, SOURCE
from runtime import (
    APIS,
    CALL_TO_TARGET,
    PATTERNS,
    PATTERN_CALL_OFFSETS,
    PROLOGUES,
    SECTION,
    SYN_PAT_BASES,
    SYN_TARGETS,
    Runtime,
    expected_synthetic_sites,
    fixture,
    write_call,
)


@pytest.mark.parametrize("runtime", ("lua52", "luajit21"))
def test_synthetic_iwdee_installs_cleanly(runtime: str) -> None:
    Runtime(runtime=runtime).run().assert_active()


@pytest.mark.parametrize("runtime", ("lua52", "luajit21"))
def test_idempotent_reload_and_repeated_init(runtime: str) -> None:
    r = Runtime(runtime=runtime).run()
    r.lua.execute(SOURCE.read_bytes(), name=b"@M_CIPDLG.lua")
    r.lua.execute(b"Meter.listener(); Meter.listener()")
    assert r.meter[b"registrations"] == 1
    r.assert_active()


def test_eeex_inactive_and_print_fallback() -> None:
    r = Runtime().run(b"EEex_Active = false; io = nil")
    r.assert_inactive("inactive: EEex is required")
    assert r.meter[b"registrations"] == 0


@pytest.mark.parametrize("api", APIS)
def test_missing_each_required_api(api: str) -> None:
    r = Runtime().run(f"{api} = nil".encode())
    r.assert_inactive("inactive: missing EEex API " + api)
    assert r.meter[b"registrations"] == 0


def test_missing_lua_call_return_type_table() -> None:
    r = Runtime().run(b"EEex_LuaCallReturnType = nil")
    r.assert_inactive("inactive: missing EEex API EEex_LuaCallReturnType")
    assert r.meter[b"registrations"] == 0


@pytest.mark.parametrize("mutate,reason", [
    (lambda d: d.__setitem__(slice(0, 2), b"NO"), "unsupported executable header"),
    (lambda d: struct.pack_into("<I", d, 0x3C, 0x20), "invalid PE header offset"),
    (lambda d: struct.pack_into("<I", d, 0x3C, 0x900), "invalid PE header offset"),
    (lambda d: d.__setitem__(slice(0x80, 0x84), b"BAD!"), "unsupported executable format"),
    (lambda d: struct.pack_into("<H", d, 0x84, 0x014C), "unsupported executable format"),
    (lambda d: struct.pack_into("<H", d, 0x86, 0), "invalid executable sections"),
    (lambda d: struct.pack_into("<H", d, 0x86, 97), "invalid executable sections"),
    (lambda d: struct.pack_into("<H", d, 0x94, 96), "invalid executable sections"),
    (lambda d: struct.pack_into("<H", d, 0x98, 0x10B), "unsupported optional header"),
    (lambda d: struct.pack_into("<I", d, 0x88, 0x6A18D73D), "unsupported engine build"),  # BG2:EE stamp rejected
    (lambda d: struct.pack_into("<I", d, 0xD0, 0x3563001), "unsupported engine build"),
    (lambda d: struct.pack_into("<I", d, SECTION + 8, 0x4000000), "invalid executable section bounds"),
])
def test_pe_header_and_build_guards(mutate, reason: str) -> None:
    data = fixture()
    mutate(data)
    Runtime(data).run().assert_inactive(reason)


@pytest.mark.parametrize("name", list(PATTERNS))
@pytest.mark.parametrize("kind", ("missing", "duplicate", "non_exec_only"))
def test_pattern_uniqueness_guards(name: str, kind: str) -> None:
    data = fixture()
    site = SYN_PAT_BASES[name]
    pat = PATTERNS[name]
    if kind == "missing":
        data[site] ^= 0xFF
        expected = f"expected one {name} pattern, found 0"
    elif kind == "duplicate":
        dup_at = 0x4800
        data[dup_at : dup_at + len(pat)] = pat
        expected = f"expected one {name} pattern, found 2"
    else:
        data[site] ^= 0xFF
        struct.pack_into("<H", data, 0x86, 2)
        sec2 = SECTION + 40
        struct.pack_into("<II", data, sec2 + 8, 0x1000, 0x6000)
        struct.pack_into("<I", data, sec2 + 36, 0x40000040)
        data[0x6100 : 0x6100 + len(pat)] = pat
        expected = f"expected one {name} pattern, found 0"
    Runtime(data).run().assert_inactive(expected)


@pytest.mark.parametrize("target_name", list(SYN_TARGETS))
def test_helper_prologue_mismatch_guards(target_name: str) -> None:
    data = fixture()
    data[SYN_TARGETS[target_name]] ^= 0xFF
    Runtime(data).run().assert_inactive("unexpected helper prologue")


@pytest.mark.parametrize("pat_name", list(PATTERN_CALL_OFFSETS))
def test_post_call_layout_guards(pat_name: str) -> None:
    data = fixture()
    call_site = SYN_PAT_BASES[pat_name] + PATTERN_CALL_OFFSETS[pat_name]
    data[call_site + 5] ^= 0xFF
    Runtime(data).run().assert_inactive("engine layout mismatch in " + pat_name)


@pytest.mark.parametrize("pat_name", list(PATTERN_CALL_OFFSETS))
def test_call_target_bounds_guards(pat_name: str) -> None:
    data = fixture()
    call_site = SYN_PAT_BASES[pat_name] + PATTERN_CALL_OFFSETS[pat_name]
    write_call(data, call_site, 0x6000)  # outside [0x1000, 0x5000) executable section
    Runtime(data).run().assert_inactive("invalid call target bounds for ")


def test_inconsistent_reply_hold_targets_guard() -> None:
    data = fixture()
    alt_hold = 0x2700
    data[alt_hold : alt_hold + len(PROLOGUES["ReplyHold"])] = PROLOGUES["ReplyHold"]
    call_site = SYN_PAT_BASES["DisplayHold3"] + PATTERN_CALL_OFFSETS["DisplayHold3"]
    write_call(data, call_site, alt_hold)
    Runtime(data).run().assert_inactive("inconsistent CGameDialogReply::Hold targets")


@pytest.mark.parametrize("runtime", ("lua52", "luajit21"))
def test_world_end_dialog_chains_eeex_uncapfps_indirect_and_relative_jumps(runtime: str) -> None:
    entry_rva = SYN_PAT_BASES["WorldEndDialogBody"] - 18

    # Case 1: EEex UncapFPS 14-byte FF 25 [rip+0] <64-bit EEex.dll CScreenWorld::Override_EndDialog>
    data_ff25 = fixture()
    eeex_dll_target = 0x00007FF812345678
    data_ff25[entry_rva : entry_rva + 14] = b"\xFF\x25\x00\x00\x00\x00" + struct.pack("<Q", eeex_dll_target)
    Runtime(data_ff25, runtime=runtime).run().assert_active(expected_orig_end=eeex_dll_target)

    # Case 2: 5-byte relative E9 jump
    data_e9 = fixture()
    rel_target_rva = 0x2680
    data_e9[entry_rva : entry_rva + 5] = b"\xE9" + struct.pack("<i", rel_target_rva - (entry_rva + 5))
    r_e9 = Runtime(data_e9, runtime=runtime)
    r_e9.run().assert_active(expected_orig_end=r_e9.base + rel_target_rva)

    # Case 3: Corrupted unknown bytes at entry rejected cleanly
    data_bad = fixture()
    data_bad[entry_rva] = 0xCC
    Runtime(data_bad, runtime=runtime).run().assert_inactive("engine layout mismatch in WorldEndDialogPrologue")


@pytest.mark.parametrize("failure,fail_at,reason", [
    ("malloc_null", 0, "failed to allocate party dialog context"),
    ("malloc_throw", 0, "injected malloc failure"),
    ("memset_throw", 0, "injected memset failure"),
    *[("near_throw", i, "injected near failure") for i in range(1, 11)],
    *[("jit_throw", i, "injected write failure") for i in range(1, 9)],
    *[("silent", i, "hook write verification failed") for i in range(1, 9)],
    *[("partial", i, "injected partial write") for i in range(1, 9)],
    *[("wrong_target", i, "hook write verification failed") for i in range(1, 9)],
])
def test_allocation_and_patch_failures_roll_back_cleanly(failure: str, fail_at: int, reason: str) -> None:
    Runtime(fixture(), failure=failure, fail_at=fail_at).run().assert_inactive(reason)


def test_hook_site_changed_before_patch_rolls_back() -> None:
    r = Runtime(fixture())
    site4 = r.base + expected_synthetic_sites()[3]
    hook = (
        f"local orig = EEex_DisableCodeProtection; "
        f"EEex_DisableCodeProtection = function() orig(); edits[{site4}] = 0xCC end"
    ).encode()
    r.run(hook)
    assert not r.state[b"installed"]
    assert b"hook site changed during installation" in r.state[b"status"]
    assert r.meter[b"activeAllocs"] == 0
    assert r.meter[b"disable"] == r.meter[b"enable"] == 1


@pytest.mark.parametrize("runtime", ("lua52", "luajit21"))
def test_real_icewind_exe_read_only_install_and_exact_vas(runtime: str) -> None:
    if IWD_CLEAN_DIR is None or not (IWD_CLEAN_DIR / "icewind.exe").is_file():
        pytest.skip("set IWD_CLEAN_DIR to a local IWD:EE 2.7.3.0 directory to run read-only exe check")
    exe_path = IWD_CLEAN_DIR / "icewind.exe"

    raw = exe_path.read_bytes()
    pe_off = struct.unpack_from("<I", raw, 0x3C)[0]
    num_sec = struct.unpack_from("<H", raw, pe_off + 6)[0]
    opt_sz = struct.unpack_from("<H", raw, pe_off + 20)[0]
    img_base = struct.unpack_from("<Q", raw, pe_off + 24 + 24)[0]

    lua = {"lua52": lua52, "luajit21": luajit21}[runtime].LuaRuntime(encoding=None)
    lua.globals()[b"base"] = img_base
    lua.globals()[b"failure"] = b"none"
    lua.globals()[b"fail_at"] = 0

    sec_table = lua.table()
    sec_table[1] = lua.table_from({b"first": img_base, b"last": img_base + 0x1000, b"bytes": raw[:0x1000]})
    sec_idx = 2
    sec_off = pe_off + 24 + opt_sz
    for i in range(num_sec):
        _name, vsize, rva, raw_sz, raw_ptr, _, _, _, _, chars = struct.unpack_from("<8sIIIIIIHHI", raw, sec_off + i * 40)
        if (chars >> 29) & 1:
            chunk = raw[raw_ptr : raw_ptr + min(vsize, raw_sz)]
            if len(chunk) < vsize:
                chunk = chunk + b"\x00" * (vsize - len(chunk))
            sec_table[sec_idx] = lua.table_from({
                b"first": img_base + rva,
                b"last": img_base + rva + vsize,
                b"bytes": chunk,
            })
            sec_idx += 1

    lua.globals()[b"sparseSections"] = sec_table
    lua.execute((Path(__file__).parent / "runtime_stubs.lua").read_bytes())
    lua.execute(SOURCE.read_bytes(), name=b"@M_CIPDLG.lua")
    lua.execute(b"Meter.listener()")

    state = lua.globals()[b"CZIwdPartyDialog"]
    meter = lua.globals()[b"Meter"]
    assert state[b"installed"] is True, state[b"status"]
    assert meter[b"near"] == 10
    assert meter[b"jit"] == 8

    expected_vas = (
        0x1402FB287,
        0x14019876D,
        0x1401975DF,
        0x140196765,
        0x1401969EE,
        0x140196BE1,
        0x140195CC3,
        0x1402EFD60,
    )
    for idx, va in enumerate(expected_vas, 1):
        assert meter[b"sites"][idx] == va

    # Verify ctxPtr resolved exact SetDialogTokens and UpdateTokens addresses
    ctx_ptr = state[b"ctxPtr"]
    heap_entry = lua.globals()[b"heap"][ctx_ptr][b"bytes"]
    raw_ctx = bytes((heap_entry[i] or 0) for i in range(16))
    fn_set_dlg, fn_upd_tok = struct.unpack("<2Q", raw_ctx)
    assert fn_set_dlg == 0x1402F9210
    assert fn_upd_tok == 0x140298E70
