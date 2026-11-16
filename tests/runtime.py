"""Execute M_CIPDLG.lua against bounded synthetic or read-only real PE images; no process access."""
from __future__ import annotations

import struct
from pathlib import Path

from lupa import lua52, luajit21

from conftest import IWD_CLEAN_DIR, ROOT, SOURCE

PATTERNS = {
    "ScreenStartCall": bytes.fromhex("0048398A080200007505E8A385FEFF498B8FE8070000498BD6E8"),
    "StartHoldCall": bytes.fromhex("E874EF2600498D4E2848895C24284D8BC7488D542428E8"),
    "HandleDisplayCall": bytes.fromhex("288B842480000000448BCB448BC589442420488BD6488BCFE8"),
    "DisplayHold1": bytes.fromhex("84E1010000F60120488BF90F84D50100004C8B75A0498BD6E8"),
    "DisplayHold2": bytes.fromhex("CE488B14C84885D20F84B3010000488BFA488B55A0488BCFE8"),
    "DisplayHold3": bytes.fromhex("14C84885D20F84930200004C8B75A0488BFA498BD6488BCFE8"),
    "AsyncPickCall": bytes.fromhex("C747600100000083F8FE750433F6EB1A488B4F08488B0CC1E8"),
    "WorldEndDialogBody": bytes.fromhex("33ED488BF189A998000000488B05C4D737004C8B8010110000"),
    "SetDialogTokens": bytes.fromhex("48895C242055574157488BEC4883EC60488B05B11737004833C4488945F8"),
    "UpdateTokens": bytes.fromhex("405553565741544156488BEC4883EC78488B05511B3D004833C4488945F0"),
}

WORLD_END_HEAD18 = bytes.fromhex("405355564883EC30C781D00A000006000000")

POST_CALL_GUARDS = {
    "ScreenStartCall": bytes.fromhex("85C00F84B4000000498B"),
    "StartHoldCall": bytes.fromhex("488D4C24288BD8E882EF"),
    "HandleDisplayCall": bytes.fromhex("488B5C247833C04883C4"),
    "DisplayHold1": bytes.fromhex("85C00F84BA0100006641"),
    "DisplayHold2": bytes.fromhex("85C00F849C010000488B"),
    "DisplayHold3": bytes.fromhex("85C00F84720200008B07"),
    "AsyncPickCall": bytes.fromhex("837F6000488BF00F8447"),
}

PATTERN_CALL_OFFSETS = {
    name: len(PATTERNS[name]) - 1
    for name in POST_CALL_GUARDS
}

PROLOGUES = {
    "StartDialog": bytes.fromhex("48895C24185556574154"),
    "CondHold": bytes.fromhex("40535556415441554156"),
    "EntryDisplay": bytes.fromhex("48895C24205556574154"),
    "ReplyHold": bytes.fromhex("48895C24205557415648"),
    "ReplyPick": bytes.fromhex("4C8BDC535741564881EC"),
}

APIS = (
    "EEex_GameState_AddInitializedListener", "EEex_GetImageBase", "EEex_ReadLString",
    "EEex_Read8", "EEex_Read16", "EEex_Read32", "EEex_Write8", "EEex_BAnd",
    "EEex_Malloc", "EEex_Free", "EEex_Memset", "EEex_FlattenTable", "EEex_GenLuaCall",
    "EEex_JITNear", "EEex_JITAt", "EEex_DisableCodeProtection", "EEex_EnableCodeProtection",
)

IWD_STAMP = 0x6A18D7E9
IWD_IMAGE_SIZE = 0x3563000

# Synthetic layout inside a compact 0x8000-byte test image.
SECTION = 0x188
SYN_PAT_BASES = {
    "ScreenStartCall": 0x1100,
    "StartHoldCall": 0x1200,
    "HandleDisplayCall": 0x1300,
    "DisplayHold1": 0x1400,
    "DisplayHold2": 0x1500,
    "DisplayHold3": 0x1600,
    "AsyncPickCall": 0x1700,
    "WorldEndDialogBody": 0x1812,
    "SetDialogTokens": 0x1900,
    "UpdateTokens": 0x1A00,
}

SYN_TARGETS = {
    "StartDialog": 0x2100,
    "CondHold": 0x2200,
    "EntryDisplay": 0x2300,
    "ReplyHold": 0x2400,
    "ReplyPick": 0x2500,
}

CALL_TO_TARGET = {
    "ScreenStartCall": "StartDialog",
    "StartHoldCall": "CondHold",
    "HandleDisplayCall": "EntryDisplay",
    "DisplayHold1": "ReplyHold",
    "DisplayHold2": "ReplyHold",
    "DisplayHold3": "ReplyHold",
    "AsyncPickCall": "ReplyPick",
}


def write_call(buf: bytearray, site: int, target: int) -> None:
    buf[site] = 0xE8
    struct.pack_into("<i", buf, site + 1, target - (site + 5))


def fixture() -> bytearray:
    data = bytearray(0x8000)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HHI", data, 0x84, 0x8664, 1, IWD_STAMP)
    struct.pack_into("<H", data, 0x94, 0xF0)
    struct.pack_into("<H", data, 0x98, 0x20B)
    struct.pack_into("<I", data, 0xD0, IWD_IMAGE_SIZE)
    struct.pack_into("<II", data, SECTION + 8, 0x4000, 0x1000)
    struct.pack_into("<I", data, SECTION + 36, 0x60000020)

    for name, rva in SYN_TARGETS.items():
        blob = PROLOGUES[name]
        data[rva : rva + len(blob)] = blob

    for name, rva in SYN_PAT_BASES.items():
        pat = bytearray(PATTERNS[name])
        data[rva : rva + len(pat)] = pat
        if name == "WorldEndDialogBody":
            data[rva - 18 : rva] = WORLD_END_HEAD18
        elif name in PATTERN_CALL_OFFSETS:
            call_site = rva + PATTERN_CALL_OFFSETS[name]
            write_call(data, call_site, SYN_TARGETS[CALL_TO_TARGET[name]])
            post = POST_CALL_GUARDS[name]
            data[call_site + 5 : call_site + 5 + len(post)] = post

    return data


def expected_synthetic_sites() -> tuple[int, ...]:
    return (
        *(
            SYN_PAT_BASES[name] + PATTERN_CALL_OFFSETS[name]
            for name in (
                "ScreenStartCall",
                "StartHoldCall",
                "HandleDisplayCall",
                "DisplayHold1",
                "DisplayHold2",
                "DisplayHold3",
                "AsyncPickCall",
            )
        ),
        SYN_PAT_BASES["WorldEndDialogBody"] - 18,
    )


class Runtime:
    def __init__(
        self,
        data: bytes | bytearray | None = None,
        *,
        runtime: str = "lua52",
        base: int = 0x140000000,
        failure: str = "none",
        fail_at: int = 0,
        sites: tuple[int, ...] | None = None,
    ):
        self.base = base
        self.sites = sites if sites is not None else expected_synthetic_sites()
        self.original = bytes(data if data is not None else fixture())
        self.lua = {"lua52": lua52, "luajit21": luajit21}[runtime].LuaRuntime(encoding=None)
        self.lua.globals()[b"image"] = self.original
        self.lua.globals()[b"base"] = base
        self.lua.globals()[b"failure"] = failure.encode()
        self.lua.globals()[b"fail_at"] = fail_at
        self.lua.execute((Path(__file__).parent / "runtime_stubs.lua").read_bytes())

    def run(self, extra: bytes = b"", initialize: bool = True) -> "Runtime":
        if extra:
            self.lua.execute(extra)
        self.lua.execute(SOURCE.read_bytes(), name=b"@M_CIPDLG.lua")
        if initialize:
            self.lua.execute(b"if Meter.listener then Meter.listener() end")
        return self

    @property
    def state(self):
        return self.lua.globals()[b"CZIwdPartyDialog"]

    @property
    def meter(self):
        return self.lua.globals()[b"Meter"]

    def heap_bytes(self, addr: int, length: int) -> bytes:
        for base_addr, entry in self.lua.globals()[b"heap"].items():
            if entry and entry[b"alive"] is True and base_addr <= addr and addr + length <= base_addr + entry[b"size"]:
                raw = entry[b"bytes"]
                return bytes((raw[addr - base_addr + i] or 0) for i in range(length))
        raise AssertionError(f"no live heap allocation covers {addr:#x}+{length:#x}")

    def image_after(self) -> bytes:
        result = bytearray(self.original)
        for address, value in self.lua.globals()[b"edits"].items():
            result[address - self.base] = value
        return bytes(result)

    def assert_active(self, expected_orig_end: int | None = None) -> None:
        assert self.state[b"installed"] is True, self.state[b"status"]
        expected_near = 9 if expected_orig_end is not None else 10
        assert self.meter[b"near"] == expected_near
        assert self.meter[b"jit"] == 8
        assert self.meter[b"disable"] == self.meter[b"enable"] == 1
        assert self.meter[b"mallocs"] == 1 and self.meter[b"activeAllocs"] == 1
        assert self.meter[b"destroyedRegistrations"] == 1
        assert len(self.meter[b"logs"]) == 1

        ctx_ptr = self.state[b"ctxPtr"]
        fn_set_dlg, fn_upd_tok = struct.unpack("<2Q", self.heap_bytes(ctx_ptr, 0x10))
        assert fn_set_dlg == self.base + SYN_PAT_BASES["SetDialogTokens"]
        assert fn_upd_tok == self.base + SYN_PAT_BASES["UpdateTokens"]
        assert self.heap_bytes(ctx_ptr + 0x10, 0x20) == b"\x00" * 0x20
        (fn_orig_end,) = struct.unpack("<Q", self.heap_bytes(ctx_ptr + 0x30, 0x08))
        if expected_orig_end is not None:
            assert fn_orig_end == expected_orig_end
        else:
            assert fn_orig_end == self.meter[b"targets"][1]
        assert self.heap_bytes(ctx_ptr + 0x38, 0x08) == b"\x00" * 0x08

        tramp_offset = 1 if expected_orig_end is not None else 2
        expected = bytearray(self.original)
        for i, rva in enumerate(self.sites, 1):
            at = self.base + rva
            assert self.meter[b"sites"][i] == at
            target = self.meter[b"targets"][i + tramp_offset]
            expected[rva : rva + 5] = b"\xE9" + struct.pack("<i", target - at - 5)
        assert self.image_after() == bytes(expected)

    def assert_inactive(self, reason: str) -> None:
        assert not self.state[b"installed"]
        assert reason.encode() in self.state[b"status"], self.state[b"status"]
        assert len(self.meter[b"logs"]) == 1
        assert self.meter[b"disable"] == self.meter[b"enable"]
        assert self.meter[b"activeAllocs"] == 0
        assert self.image_after() == self.original
