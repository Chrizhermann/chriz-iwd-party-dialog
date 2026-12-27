"""End-to-end Lua 5.2 + LuaJIT 2.1 dialogue session, classifier, deduplication, speaker, and token tests."""
from __future__ import annotations

import struct
from pathlib import Path

import pytest

from conftest import IWD_MODDED_DIR
from runtime import Runtime

HARNESS_LUA = rb"""
-- Realistic EEex object/sprite/condition/dialog emulation in pure Lua for behavioral tests.
spritesById = {}
portraits = {} -- 0..5 -> spriteId
nextPtr = 0x70000000

local function allocPtr(obj, utype)
    nextPtr = nextPtr + 0x100
    obj.__ptr = nextPtr
    obj.__utype = utype
    ud_registry[nextPtr] = obj
    return obj
end

function makeArea(resref)
    return allocPtr({ m_resref = { get = function() return resref end } }, 'CGameArea')
end

function makeSprite(cfg)
    -- Give each sprite its own distinct embedded m_currentArea CResRef userdata pointer (matching real CGameSprite layout),
    -- while m_pArea points to the shared CGameArea* instance!
    local areaRes = cfg.area and cfg.area.m_resref:get() or ''
    local embeddedCurArea = allocPtr({ get = function() return areaRes end }, 'CResRef')
    local sp = allocPtr({
        m_id = cfg.id,
        name = cfg.name or ('Char' .. tostring(cfg.id)),
        portrait = (cfg.portrait ~= nil) and cfg.portrait or -1,
        class = cfg.class or 2,       -- FIGHTER
        kit = cfg.kit or 0x4000,      -- TRUECLASS
        race = cfg.race or 1,         -- HUMAN
        align = cfg.align or 0x11,    -- LAWFUL_GOOD
        gender = cfg.gender or 1,     -- MALE
        intStat = cfg.intStat or 10,
        chrStat = cfg.chrStat or 10,
        level = cfg.level or 5,
        origClass = cfg.origClass or 0,
        stateFlags = cfg.stateFlags or 0,
        m_pArea = cfg.area,
        m_currentArea = embeddedCurArea,
        m_pendingTriggers = {},
        lastTalkedToId = -1,
        lastTalkedToSentId = -1,
    }, 'CGameSprite')
    sp.virtual_GetAIType = function(self) return { spriteId = self.m_id } end
    sp.m_lTalkedTo = { Set = function(_, ai) sp.lastTalkedToId = ai and ai.spriteId or -1 end }
    sp.m_lTalkedToSent = { Set = function(_, ai) sp.lastTalkedToSentId = ai and ai.spriteId or -1 end }
    spritesById[sp.m_id] = sp
    if sp.portrait >= 0 and sp.portrait <= 5 then
        portraits[sp.portrait] = sp.m_id
    end
    return sp
end

function EEex_GameObject_Get(id) return spritesById[id] end
function EEex_GameObject_IsSprite(obj) return type(obj) == 'table' and obj.__utype == 'CGameSprite' end
function EEex_Sprite_GetInPortrait(slot)
    local id = portraits[slot]
    return id and spritesById[id] or nil
end
function EEex_Sprite_GetInPortraitID(slot)
    return portraits[slot] or -1
end
function EEex_Sprite_GetPortraitIndex(sp) return sp and sp.portrait or -1 end
function EEex_Sprite_GetName(sp) return sp and sp.name or '' end
function EEex_Sprite_GetState(sp) return sp and sp.stateFlags or 0 end

worldObj = allocPtr({}, 'CScreenWorld')
gameObj = allocPtr({}, 'CInfGame')
EngineGlobals = {
    g_pBaldurChitin = {
        m_pEngineWorld = worldObj,
        m_pObjectGame = gameObj,
    },
}

-- Global variables map for script triggers
globalsMap = {}

-- Class group matcher matching IWD:EE CLASS.IDS semantics (202 MAGE_ALL, 204 CLERIC_ALL, 205 THIEF_ALL, 206 BARD_ALL, 207 PALADIN_ALL, 208 DRUID_ALL, 209 RANGER_ALL)
local function classMatches(spClass, targetClass)
    if spClass == targetClass then return true end
    if targetClass == 202 then return spClass == 1 or spClass == 7 or spClass == 10 or spClass == 13 or spClass == 14 or spClass == 17 or spClass == 19 end
    if targetClass == 204 then return spClass == 3 or spClass == 8 or spClass == 14 or spClass == 15 or spClass == 17 or spClass == 18 end
    if targetClass == 205 then return spClass == 4 or spClass == 9 or spClass == 10 or spClass == 13 or spClass == 15 end
    if targetClass == 206 then return spClass == 5 end
    if targetClass == 207 then return spClass == 6 end
    if targetClass == 208 then return spClass == 11 or spClass == 16 or spClass == 21 end -- Note: in IE 2.7, SHAMAN (21) matches DRUID_ALL (208), hence !Class(SHAMAN)!
    if targetClass == 209 then return spClass == 12 or spClass == 18 end
    return false
end

local function alignMatches(spAlign, mask)
    if spAlign == mask then return true end
    if mask == 0x01 then return EEex_BAnd(spAlign, 0x0F) == 1 end -- MASK_GOOD
    if mask == 0x02 then return EEex_BAnd(spAlign, 0x0F) == 2 end -- MASK_GENEUTRAL
    if mask == 0x03 then return EEex_BAnd(spAlign, 0x0F) == 3 end -- MASK_EVIL
    if mask == 0x10 then return EEex_BAnd(spAlign, 0xF0) == 0x10 end -- MASK_LAWFUL
    if mask == 0x30 then return EEex_BAnd(spAlign, 0xF0) == 0x30 end -- MASK_CHAOTIC
    return false
end

local function resolveTargetSprite(trig, speaker)
    local sc0 = trig.m_triggerCause.m_SpecialCase:get(0)
    local name = trig.m_triggerCause.m_name:get()
    if name ~= '' then
        for _, sp in pairs(spritesById) do
            if sp.name == name then return sp end
        end
        return nil
    end
    if sc0 == 1 then return speaker end -- Myself
    if sc0 == 19 then return spritesById[speaker.lastTalkedToId] end -- LastTalkedToBy
    if sc0 == 27 then return EEex_Sprite_GetInPortrait(0) end -- Protagonist (Player1)
    if sc0 >= 21 and sc0 <= 26 then return EEex_Sprite_GetInPortrait(sc0 - 21) end -- Player1..Player6
    if sc0 == 115 then return EEex_LuaObject end -- EEex_LuaObject
    if sc0 == 116 then
        local aux = EEex_GetUDAux(speaker)
        return aux and spritesById[aux['EEex_MatchObject']] or nil
    end
    return nil
end

local function evalSingleTrigger(trig, speaker)
    local tid = trig.m_triggerID
    local raw = false
    if tid == 0x400F then -- Global
        raw = (globalsMap[trig.varName or ''] or 0) == (trig.m_specificID or 0)
    else
        local t = resolveTargetSprite(trig, speaker)
        if t then
            if tid == 0x400C then raw = classMatches(t.class, trig.m_specificID)
            elseif tid == 0x40BB then raw = (t.kit == trig.m_specificID)
            elseif tid == 0x4017 then raw = (t.race == trig.m_specificID)
            elseif tid == 0x40EA then raw = (t.origClass == trig.m_specificID)
            elseif tid == 0x40FD then raw = classMatches(t.class, trig.m_specificID) and (t.level == trig.m_specific2)
            elseif tid == 0x40FE then raw = classMatches(t.class, trig.m_specificID) and (t.level > trig.m_specific2)
            elseif tid == 0x40FF then raw = classMatches(t.class, trig.m_specificID) and (t.level < trig.m_specific2)
            elseif tid == 0x405C then raw = alignMatches(t.align, trig.m_specificID)
            elseif tid == 0x401D then raw = (t.gender == trig.m_specificID) -- Gender
            elseif tid == 0x4045 then -- CheckStatGT(O, val, stat)
                local st = (trig.m_specific2 == 38 and t.intStat) or (trig.m_specific2 == 42 and t.chrStat) or 10
                raw = st > trig.m_specificID
            elseif tid == 0x4046 then -- CheckStatLT(O, val, stat)
                local st = (trig.m_specific2 == 38 and t.intStat) or (trig.m_specific2 == 42 and t.chrStat) or 10
                raw = st < trig.m_specificID
            end
        end
    end
    if EEex_BAnd(trig.m_flags or 0, 1) ~= 0 then
        return not raw
    end
    return raw
end

function makeTrigger(cfg)
    local spec = { [0] = cfg.spec0 or 0, [1] = cfg.spec1 or 0 }
    local nameVal = cfg.name or ''
    return {
        m_triggerID = cfg.tid,
        m_flags = cfg.neg and 1 or 0,
        m_specificID = cfg.specID or 0,
        m_specific2 = cfg.spec2 or 0,
        m_specific3 = cfg.spec3 or 0,
        varName = cfg.varName,
        m_triggerCause = {
            m_name = { get = function() return nameVal end, m_pchData = { get = function() return nameVal end } },
            m_EnemyAlly = cfg.ea or 0,
            m_General = 0, m_Race = 0, m_Class = 0, m_Specifics = 0, m_Gender = 0, m_Alignment = 0,
            m_Instance = 0,
            m_SpecialCase = {
                get = function(_, i) return spec[i] or 0 end,
                set = function(_, i, v) spec[i] = v end,
            },
        },
    }
end

function makeCondition(triggers)
    local cond = allocPtr({ m_triggerList = triggers }, 'CAICondition')
    cond.Hold = function(self, _pending, speaker)
        local i = 1
        local list = self.m_triggerList
        while i <= #list do
            local tr = list[i]
            if tr.m_triggerID == 0x40E0 then
                i = i + 2
            elseif tr.m_triggerID == 0x4089 then
                local k = tr.m_specificID
                local anyOk = false
                i = i + 1
                local seen = 0
                while seen < k and i <= #list do
                    if evalSingleTrigger(list[i], speaker) then anyOk = true end
                    seen = seen + 1
                    i = i + 1
                end
                if not anyOk then return 0 end
            else
                if not evalSingleTrigger(tr, speaker) then return 0 end
                i = i + 1
            end
        end
        return 1
    end
    return cond
end

function makeDialog(resref, charIdx)
    return allocPtr({
        m_file = { get = function() return resref end },
        m_characterIndex = charIdx,
    }, 'CGameDialogSprite')
end

function makeReply(cfg)
    -- Allocate 256 bytes in heap so EEex_Read8(replyPtr) reads exact reply flags!
    local addr = EEex_Malloc(256)
    local flags = cfg.flags
    if flags == nil then
        flags = 1 -- bit 0: hasText
        if cfg.cond then flags = flags + 2 end
        if cfg.resp and cfg.resp ~= '' then flags = flags + 4 end
    end
    EEex_Write8(addr, flags >= 128 and flags - 256 or flags)

    local respVal = cfg.resp or ''
    local nextDlg = cfg.nextDlg or ''
    local r = {
        __ptr = addr,
        __utype = 'CGameDialogReply',
        m_replyText = cfg.strref or 100,
        m_nextDialog = { get = function() return nextDlg end },
        m_nextEntryIndex = cfg.nextIdx or 0,
        m_condition = cfg.cond,
        m_needToParseResponse = (cfg.needParseResp ~= nil) and cfg.needParseResp or 1,
        m_responseString = {
            m_pchData = { get = function() return respVal end },
            SetFromChars = function(_, s) respVal = s end,
            get = function() return respVal end,
        },
    }
    ud_registry[addr] = r
    if cfg.cond then
        ud_registry[addr + 0x10] = cfg.cond
    end
    return r
end

-- Simulate fnApplyMailbox execution so token state matches native hook execution!
tokenHistory = {}
function flushMailbox()
    local ctx = CZIwdPartyDialog.ctxPtr
    if not ctx or ctx == 0 then return end
    local function u64(off)
        local lo = EEex_Read32(ctx + off) % 0x100000000
        local hi = EEex_Read32(ctx + off + 4) % 0x100000000
        return lo + hi * 0x100000000
    end
    local function zero64(off)
        for j = 0, 7 do EEex_Write8(ctx + off + j, 0) end
    end
    local wPtr = u64(0x10)
    local gPtr = u64(0x18)
    local sPtr = u64(0x20)
    local keepCn = u64(0x28)
    if wPtr == 0 and gPtr == 0 then return end
    local sp = EEex_PtrToUD(sPtr, 'CGameSprite')
    if wPtr ~= 0 and sp then
        zero64(0x10)
        tokens['GABBER'] = sp.name
        tokens['RACE'] = tostring(sp.race)
        tokens['CLASS'] = tostring(sp.class)
        tokens['GIRLBOY'] = (sp.gender == 2) and 'girl' or 'boy'
        tokenHistory[#tokenHistory + 1] = { kind = 'dialog', id = sp.m_id, name = sp.name }
    end
    if gPtr ~= 0 and sp then
        zero64(0x18)
        tokens['CHARNAME'] = sp.name
        tokens['PRO_RACE'] = tostring(sp.race)
        tokens['PRO_CLASS'] = tostring(sp.class)
        tokens['PRO_GIRLBOY'] = (sp.gender == 2) and 'girl' or 'boy'
        tokenHistory[#tokenHistory + 1] = { kind = 'pro', id = sp.m_id, name = sp.name }
    end
    if keepCn ~= 0 then
        zero64(0x28)
        CIPDLG_RestoreCharname()
    end
end
"""


def make_env(runtime: str = "lua52") -> Runtime:
    r = Runtime(runtime=runtime).run(HARNESS_LUA)
    assert r.state[b"installed"] is True, r.state[b"status"]
    return r


@pytest.mark.parametrize("runtime", ("lua52", "luajit21"))
@pytest.mark.parametrize("spec0", (19, 27, 21))  # LastTalkedToBy, Protagonist (cdtweaks 1290), Player1
def test_positive_class_kit_race_and_compound_checks(runtime: str, spec0: int) -> None:
    r = make_env(runtime)
    r.lua.execute(f"""
        local area1 = makeArea('AR1000')
        local p1 = makeSprite{{ id = 101, name = 'Aldric', portrait = 0, class = 2, race = 1, align = 0x22, gender = 1, area = area1 }} -- True Neutral Human Fighter
        local p2 = makeSprite{{ id = 102, name = 'Morwen', portrait = 1, class = 6, kit = 0x4024, race = 1, align = 0x33, gender = 2, area = area1 }} -- Blackguard (Paladin class 6 + Blackguard kit 0x4024!)
        local p3 = makeSprite{{ id = 103, name = 'SirRowan', portrait = 2, class = 6, kit = 0x4004, race = 1, align = 0x11, gender = 1, area = area1 }} -- Cavalier Paladin
        local p4 = makeSprite{{ id = 104, name = 'Lyra', portrait = 3, class = 5, race = 3, align = 0x31, gender = 2, intStat = 16, chrStat = 18, area = area1 }} -- Female Half-Elf Bard
        local p5 = makeSprite{{ id = 105, name = 'Thrain', portrait = 4, class = 3, race = 4, align = 0x13, gender = 1, area = area1 }} -- Evil Dwarf Cleric
        local p6 = makeSprite{{ id = 106, name = 'Sylva', portrait = 5, class = 21, race = 2, align = 0x22, gender = 2, area = area1 }} -- Elf Shaman (class 21 matches DRUID_ALL 208!)

        local npc = makeSprite{{ id = 500, name = 'Arundel', portrait = -1, area = area1 }}
        npc.lastTalkedToId = p1.m_id
        local dlg = makeDialog('DARUNDEL', p1.m_id)

        CIPDLG_BeforeStartDialog(dlg.__ptr, npc.__ptr, worldObj.__ptr)
        assert(CZIwdPartyDialog.session.active == true)

        -- 1. Compound Paladin + !Kit(Blackguard): p2 (Blackguard) MUST NOT match; p3 (Cavalier) MUST match!
        local condPal = makeCondition({{
            makeTrigger{{ tid = 0x400C, spec0 = {spec0}, specID = 207 }},
            makeTrigger{{ tid = 0x40BB, spec0 = {spec0}, specID = 0x4024, neg = true }},
        }})
        local repPal = makeReply{{ cond = condPal, strref = 201 }}
        local origPal = condPal:Hold(npc.m_pendingTriggers, npc)
        assert(origPal == 0) -- Fails on p1 natively
        local resPal = CIPDLG_AfterReplyHold(repPal.__ptr, npc.__ptr, 3, origPal)
        assert(resPal == 1)
        assert(CZIwdPartyDialog.session.replyWinners[repPal.__ptr] == p3.m_id)

        -- 2. Compound Druid + !Class(Shaman): p6 (Shaman) matches DRUID_ALL (208) but fails !Class(21), so whole check MUST be 0!
        local condDruid = makeCondition({{
            makeTrigger{{ tid = 0x400C, spec0 = {spec0}, specID = 208 }},
            makeTrigger{{ tid = 0x400C, spec0 = {spec0}, specID = 21, neg = true }},
        }})
        local repDruid = makeReply{{ cond = condDruid, strref = 202 }}
        assert(CIPDLG_AfterReplyHold(repDruid.__ptr, npc.__ptr, 3, 0) == 0)

        -- 3. Compound Good Cleric (Class(CLERIC_ALL) & Alignment(MASK_GOOD)): p5 is Evil Cleric, p3 is Good non-Cleric -> MUST NOT cross-match!
        local condGoodCleric = makeCondition({{
            makeTrigger{{ tid = 0x400C, spec0 = {spec0}, specID = 204 }},
            makeTrigger{{ tid = 0x405C, spec0 = {spec0}, specID = 0x01 }},
        }})
        local repGC = makeReply{{ cond = condGoodCleric, strref = 203 }}
        assert(CIPDLG_AfterReplyHold(repGC.__ptr, npc.__ptr, 3, 0) == 0)

        -- 4. Race(DWARF = 4): p5 (Thrain) matches!
        local condDwarf = makeCondition({{
            makeTrigger{{ tid = 0x4017, spec0 = {spec0}, specID = 4 }},
        }})
        local repDwarf = makeReply{{ cond = condDwarf, strref = 204 }}
        assert(CIPDLG_AfterReplyHold(repDwarf.__ptr, npc.__ptr, 3, 0) == 1)
        assert(CZIwdPartyDialog.session.replyWinners[repDwarf.__ptr] == p5.m_id)

        -- 5. Female Bard with INT > 14: p4 (Lyra) matches!
        local condBard = makeCondition({{
            makeTrigger{{ tid = 0x400C, spec0 = {spec0}, specID = 206 }},
            makeTrigger{{ tid = 0x401D, spec0 = {spec0}, specID = 2 }},
            makeTrigger{{ tid = 0x4045, spec0 = {spec0}, specID = 14, spec2 = 38 }},
        }})
        local repBard = makeReply{{ cond = condBard, strref = 205 }}
        assert(CIPDLG_AfterReplyHold(repBard.__ptr, npc.__ptr, 3, 0) == 1)
        assert(CZIwdPartyDialog.session.replyWinners[repBard.__ptr] == p4.m_id)
    """.encode())


@pytest.mark.parametrize("runtime", ("lua52", "luajit21"))
def test_dead_and_different_area_exclusion_including_tiernon_necromancer(runtime: str) -> None:
    r = make_env(runtime)
    r.lua.execute(rb"""
        local area1 = makeArea('AR1000')
        local area2 = makeArea('AR1001')
        local p1 = makeSprite{ id = 1, name = 'Leader', portrait = 0, class = 2, race = 1, area = area1 }
        -- Dead Bard (STATE_DEAD = 0x800 inside 0xFC0)
        local p2 = makeSprite{ id = 2, name = 'DeadBard', portrait = 1, class = 5, race = 1, stateFlags = 0x800, area = area1 }
        -- Dwarf in another area
        local p3 = makeSprite{ id = 3, name = 'FarDwarf', portrait = 2, class = 2, race = 4, area = area2 }
        -- Dead Necromancer in Slot 4
        local p4 = makeSprite{ id = 4, name = 'DeadNecro', portrait = 3, class = 1, kit = 0x0100, stateFlags = 0x400, area = area1 }

        local npc = makeSprite{ id = 600, name = 'Tiernon', portrait = -1, area = area1 }
        npc.lastTalkedToId = p1.m_id
        local dlg = makeDialog('DTIERNON', p1.m_id)
        CIPDLG_BeforeStartDialog(dlg.__ptr, npc.__ptr, worldObj.__ptr)

        local repBard = makeReply{ cond = makeCondition({ makeTrigger{ tid = 0x400C, spec0 = 27, specID = 206 } }), strref = 10 }
        local repDwarf = makeReply{ cond = makeCondition({ makeTrigger{ tid = 0x4017, spec0 = 27, specID = 4 } }), strref = 11 }
        assert(CIPDLG_AfterReplyHold(repBard.__ptr, npc.__ptr, 3, 0) == 0)
        assert(CIPDLG_AfterReplyHold(repDwarf.__ptr, npc.__ptr, 3, 0) == 0)

        -- DTIERNON S74+1: OR(6) Kit(Player1..6, NECROMANCER=0x0100). Native Hold returns 1 because p4 is in Player4!
        local condNecro6 = makeCondition({
            makeTrigger{ tid = 0x4089, specID = 6 },
            makeTrigger{ tid = 0x40BB, spec0 = 21, specID = 0x0100 },
            makeTrigger{ tid = 0x40BB, spec0 = 22, specID = 0x0100 },
            makeTrigger{ tid = 0x40BB, spec0 = 23, specID = 0x0100 },
            makeTrigger{ tid = 0x40BB, spec0 = 24, specID = 0x0100 },
            makeTrigger{ tid = 0x40BB, spec0 = 25, specID = 0x0100 },
            makeTrigger{ tid = 0x40BB, spec0 = 26, specID = 0x0100 },
        })
        local repNecro = makeReply{ cond = condNecro6, strref = 12 }
        assert(condNecro6:Hold(npc.m_pendingTriggers, npc) == 1) -- native bug: dead Necro matched
        assert(CIPDLG_AfterReplyHold(repNecro.__ptr, npc.__ptr, 3, 1) == 0) -- our mod excludes dead Necro!

        -- Now add a living Necromancer in Slot 5 in the same area: matches and selects p5!
        local p5 = makeSprite{ id = 5, name = 'LiveNecro', portrait = 4, class = 1, kit = 0x0100, area = area1 }
        CIPDLG_BeforeDisplay(0, npc.__ptr)
        assert(CIPDLG_AfterReplyHold(repNecro.__ptr, npc.__ptr, 3, 1) == 1)
        assert(CZIwdPartyDialog.session.replyWinners[repNecro.__ptr] == p5.m_id)
    """)


@pytest.mark.parametrize("runtime", ("lua52", "luajit21"))
def test_negative_fallbacks_vs_albion_and_vexing_exceptions(runtime: str) -> None:
    r = make_env(runtime)
    r.lua.execute(rb"""
        local area1 = makeArea('AR2000')
        local p1 = makeSprite{ id = 10, name = 'DumbFighter', portrait = 0, class = 2, race = 1, intStat = 7, area = area1 }
        local p2 = makeSprite{ id = 11, name = 'SmartMage', portrait = 1, class = 1, race = 1, intStat = 18, area = area1 }
        local npc = makeSprite{ id = 700, name = 'Erevain', portrait = -1, area = area1 }
        npc.lastTalkedToId = p1.m_id

        -- 1. DEREVAIN T17: CheckStatLT(Protagonist, 9, INT) & !Race(Protagonist, ELF=2)
        -- p1 has INT 7 & !Elf; p2 has INT 18 & !Elf. Must PASS because INT<9 stays on p1 while !Elf holds for ALL!
        local dlgEr = makeDialog('DEREVAIN', p1.m_id)
        CIPDLG_BeforeStartDialog(dlgEr.__ptr, npc.__ptr, worldObj.__ptr)
        local condEr = makeCondition({
            makeTrigger{ tid = 0x4046, spec0 = 27, specID = 9, spec2 = 38 },
            makeTrigger{ tid = 0x4017, spec0 = 27, specID = 2, neg = true },
        })
        local repEr = makeReply{ cond = condEr, strref = 301 }
        assert(CIPDLG_AfterReplyHold(repEr.__ptr, npc.__ptr, 3, 1) == 1)

        -- Add an Elf in Slot 3: now !Race(ELF) fails universally -> fallback disappears!
        local p3 = makeSprite{ id = 12, name = 'ElfPaladin', portrait = 2, class = 6, kit = 0x4004, race = 2, area = area1 }
        CIPDLG_BeforeDisplay(0, npc.__ptr)
        assert(CIPDLG_AfterReplyHold(repEr.__ptr, npc.__ptr, 3, 1) == 0)

        -- 2. DOGRE De Morgan fallback: OR(2) !Class(PALADIN_ALL) Kit(BLACKGUARD)
        -- Because p3 is a non-Blackguard Paladin, this fallback MUST be suppressed in normal DLGs (DOGRE)!
        local dlgOgre = makeDialog('DOGRE', p1.m_id)
        CIPDLG_BeforeStartDialog(dlgOgre.__ptr, npc.__ptr, worldObj.__ptr)
        local condNotPal = makeCondition({
            makeTrigger{ tid = 0x4089, specID = 2 },
            makeTrigger{ tid = 0x400C, spec0 = 27, specID = 207, neg = true },
            makeTrigger{ tid = 0x40BB, spec0 = 27, specID = 0x4024 },
        })
        local repOgreFallback = makeReply{ cond = condNotPal, strref = 302 }
        assert(CIPDLG_AfterReplyHold(repOgreFallback.__ptr, npc.__ptr, 3, 1) == 0)

        -- 3. DALBION & L#INAJ blocking exception: !Class(PALADIN_ALL) stays AVAILABLE because p1 is non-Paladin!
        for _, excDlgName in ipairs({ 'DALBION', 'L#INAJ' }) do
            local dlgAlb = makeDialog(excDlgName, p1.m_id)
            CIPDLG_BeforeStartDialog(dlgAlb.__ptr, npc.__ptr, worldObj.__ptr)
            local condPeace = makeCondition({
                makeTrigger{ tid = 0x400C, spec0 = 27, specID = 207, neg = true },
            })
            local repPeace = makeReply{ cond = condPeace, strref = 303 }
            assert(CIPDLG_AfterReplyHold(repPeace.__ptr, npc.__ptr, 3, 1) == 1)
            assert(CZIwdPartyDialog.session.replyWinners[repPeace.__ptr] == p1.m_id)
        end

        -- 4. DVEXING blocking exception: !Kit(BLACKGUARD) stays AVAILABLE when p1 is a Blackguard and p2 is not!
        local p1Bg = makeSprite{ id = 20, name = 'BgMain', portrait = 0, class = 6, kit = 0x4024, race = 1, area = area1 }
        npc.lastTalkedToId = p1Bg.m_id
        local dlgVex = makeDialog('DVEXING', p1Bg.m_id)
        CIPDLG_BeforeStartDialog(dlgVex.__ptr, npc.__ptr, worldObj.__ptr)
        local condAcceptQuest = makeCondition({
            makeTrigger{ tid = 0x40BB, spec0 = 27, specID = 0x4024, neg = true },
        })
        local repVex = makeReply{ cond = condAcceptQuest, strref = 304 }
        assert(CIPDLG_AfterReplyHold(repVex.__ptr, npc.__ptr, 3, 0) == 1)
        assert(CZIwdPartyDialog.session.replyWinners[repVex.__ptr] == p2.m_id) -- SmartMage accepts quest!
    """)


@pytest.mark.parametrize("runtime", ("lua52", "luajit21"))
def test_deduplication_speaker_handover_tokens_and_giveitem_redirect(runtime: str) -> None:
    r = make_env(runtime)
    r.lua.execute(rb"""
        local area1 = makeArea('AR3000')
        local p1 = makeSprite{ id = 1, name = 'MainHero', portrait = 0, class = 2, race = 1, gender = 1, chrStat = 9, area = area1 }
        local p2 = makeSprite{ id = 2, name = 'LyraBard', portrait = 1, class = 5, race = 2, gender = 2, chrStat = 18, area = area1 }
        local p3 = makeSprite{ id = 3, name = 'BorinDwarf', portrait = 2, class = 3, race = 4, gender = 1, chrStat = 12, area = area1 }
        local npc = makeSprite{ id = 800, name = 'Calliana', portrait = -1, area = area1 }
        npc.lastTalkedToId = p1.m_id

        tokens['CHARNAME'] = 'MainHero'
        tokens['GABBER'] = 'MainHero'

        local dlg = makeDialog('DTIERNON', p1.m_id)
        CIPDLG_BeforeStartDialog(dlg.__ptr, npc.__ptr, worldObj.__ptr)
        CIPDLG_BeforeDisplay(0, npc.__ptr)

        -- Two identical replies (same strref 500, nextDlg DTIERNON, nextIdx 9, empty action) for Mage/Bard and Cleric -> deduplicated to 1!
        local repDup1 = makeReply{
            cond = makeCondition({ makeTrigger{ tid = 0x400C, spec0 = 27, specID = 206 } }),
            strref = 500, nextDlg = 'DTIERNON', nextIdx = 9, resp = '',
        }
        local repDup2 = makeReply{
            cond = makeCondition({ makeTrigger{ tid = 0x400C, spec0 = 27, specID = 204 } }),
            strref = 500, nextDlg = 'DTIERNON', nextIdx = 9, resp = '',
        }
        -- Distinct Dwarf reply (strref 501) -> NOT deduplicated!
        local repDwarf = makeReply{
            cond = makeCondition({ makeTrigger{ tid = 0x4017, spec0 = 27, specID = 4 } }),
            strref = 501, nextDlg = 'DTIERNON', nextIdx = 12,
            resp = 'GiveItemCreate("CDRELIC",Protagonist,1,0,0)\nSetGlobal("GotRelic","GLOBAL",1)',
        }
        -- Unconditional goodbye reply (strref 502)
        local repBye = makeReply{ flags = 1, strref = 502, nextDlg = '', nextIdx = -1 }

        assert(CIPDLG_AfterReplyHold(repDup1.__ptr, npc.__ptr, 3, 0) == 1)
        flushMailbox()
        assert(tokens['GABBER'] == 'LyraBard') -- preview token for button 1!

        assert(CIPDLG_AfterReplyHold(repDup2.__ptr, npc.__ptr, 3, 0) == 0) -- duplicate suppressed!

        assert(CIPDLG_AfterReplyHold(repDwarf.__ptr, npc.__ptr, 3, 0) == 1) -- distinct Dwarf option shown!
        flushMailbox()
        assert(tokens['GABBER'] == 'BorinDwarf') -- preview token for Dwarf button!

        assert(CIPDLG_AfterReplyHold(repBye.__ptr, npc.__ptr, 3, 1) == 1)
        flushMailbox()
        assert(tokens['GABBER'] == 'MainHero') -- restored for unconditional button!

        CIPDLG_AfterDisplay()
        flushMailbox()
        assert(tokens['GABBER'] == 'MainHero')

        -- Now player clicks LyraBard's reply (repDup1)!
        CIPDLG_BeforePick(repDup1.__ptr, npc.__ptr, dlg.__ptr)
        flushMailbox()
        assert(dlg.m_characterIndex == p2.m_id)
        assert(npc.lastTalkedToId == p2.m_id)
        assert(tokens['GABBER'] == 'LyraBard')
        assert(tokens['GIRLBOY'] == 'girl')
        assert(tokens['PRO_RACE'] == '2')
        assert(tokens['PRO_GIRLBOY'] == 'girl')
        assert(tokens['CHARNAME'] == 'MainHero') -- CHARNAME preserved as Player1!

        -- Follow-up state: non-CKR CheckStatGT(Protagonist, 15, CHR) evaluates on LyraBard (CHR 18), not MainHero (CHR 9)!
        CIPDLG_BeforeDisplay(0, npc.__ptr)
        local repChr = makeReply{
            cond = makeCondition({ makeTrigger{ tid = 0x4045, spec0 = 27, specID = 15, spec2 = 42 } }),
            strref = 600,
        }
        assert(CIPDLG_AfterReplyHold(repChr.__ptr, npc.__ptr, 3, 0) == 1)
        assert(CIPDLG_AfterReplyHold(repDwarf.__ptr, npc.__ptr, 3, 0) == 1)

        -- Picking BorinDwarf's GiveItemCreate(..., Protagonist, ...) rewrites target to LastTalkedToBy!
        CIPDLG_BeforePick(repDwarf.__ptr, npc.__ptr, dlg.__ptr)
        flushMailbox()
        assert(dlg.m_characterIndex == p3.m_id)
        assert(npc.lastTalkedToId == p3.m_id)
        assert(repDwarf.m_responseString:get():find('GiveItemCreate("CDRELIC",LastTalkedToBy,1,0,0)', 1, true) ~= nil)
        assert(tokens['CHARNAME'] == 'MainHero')

        -- Ending dialogue restores all tokens (including PRO_* and CHARNAME) back to MainHero (Player1)!
        CIPDLG_AfterEndDialog(worldObj.__ptr)
        flushMailbox()
        assert(CZIwdPartyDialog.session.active == false)
        assert(tokens['GABBER'] == 'MainHero')
        assert(tokens['PRO_RACE'] == '1')
        assert(tokens['PRO_GIRLBOY'] == 'boy')
        assert(tokens['CHARNAME'] == 'MainHero')
    """)


@pytest.mark.parametrize("runtime", ("lua52", "luajit21"))
def test_companion_personal_talk_untouched_and_interject_copy_trans_supported(runtime: str) -> None:
    r = make_env(runtime)
    r.lua.execute(rb"""
        local area1 = makeArea('AR4000')
        local p1 = makeSprite{ id = 1, name = 'MainFighter', portrait = 0, class = 2, race = 1, area = area1 }
        local p2 = makeSprite{ id = 2, name = 'Cassia', portrait = 1, class = 3, race = 1, area = area1 }
        local p3 = makeSprite{ id = 3, name = 'ElfBard', portrait = 2, class = 5, race = 2, area = area1 }

        -- Case A: Personal companion talk directly with Cassia (portrait 1 ~= -1) -> session stays INACTIVE!
        local dlgComp = makeDialog('L#CASSIJ', p1.m_id)
        CIPDLG_BeforeStartDialog(dlgComp.__ptr, p2.__ptr, worldObj.__ptr)
        assert(CZIwdPartyDialog.session.active == false)

        local repElfRomance = makeReply{
            cond = makeCondition({ makeTrigger{ tid = 0x4017, spec0 = 21, specID = 2 } }), -- Race(Player1, ELF)
            strref = 701,
        }
        -- MainFighter is Human (race 1); even though ElfBard is in Slot 3, personal talk stays 0!
        assert(CIPDLG_AfterReplyHold(repElfRomance.__ptr, p2.__ptr, 3, 0) == 0)

        -- Case B: World talk starts with an NPC, then EXTERNs into Cassia's L#CASSIJ (INTERJECT_COPY_TRANS)!
        local worldNpc = makeSprite{ id = 900, name = 'Townsperson', portrait = -1, area = area1 }
        worldNpc.lastTalkedToId = p1.m_id
        local dlgWorld = makeDialog('DKUTOWNG', p1.m_id)
        CIPDLG_BeforeStartDialog(dlgWorld.__ptr, worldNpc.__ptr, worldObj.__ptr)
        assert(CZIwdPartyDialog.session.active == true)

        -- Simulate EXTERN hop to Cassia (p2, portrait 1 ~= -1):
        dlgWorld.m_file = { get = function() return 'L#CASSIJ' end }
        CIPDLG_BeforeDisplay(0, p2.__ptr)

        -- Transition copied via INTERJECT_COPY_TRANS checking Class(LastTalkedToBy/Protagonist, BARD_ALL): expands to ElfBard!
        local repIctBard = makeReply{
            cond = makeCondition({ makeTrigger{ tid = 0x400C, spec0 = 19, specID = 206 } }),
            strref = 702,
        }
        assert(CIPDLG_AfterReplyHold(repIctBard.__ptr, p2.__ptr, 3, 0) == 1)
        assert(CZIwdPartyDialog.session.replyWinners[repIctBard.__ptr] == p3.m_id)

        -- Whereas an explicit Race(Player1, ELF) check on Cassia herself STILL checks Player1 only!
        assert(CIPDLG_AfterReplyHold(repElfRomance.__ptr, p2.__ptr, 3, 0) == 0)
    """)


@pytest.mark.parametrize("runtime", ("lua52", "luajit21"))
def test_opening_greeting_switches_speaker_and_tokens_on_start_hold(runtime: str) -> None:
    r = make_env(runtime)
    r.lua.execute(rb"""
        local area1 = makeArea('AR5000')
        local p1 = makeSprite{ id = 1, name = 'MainThief', portrait = 0, class = 4, race = 1, gender = 1, area = area1 }
        local p2 = makeSprite{ id = 2, name = 'LadyPaladin', portrait = 1, class = 6, kit = 0x4004, race = 1, gender = 2, area = area1 }
        local npc = makeSprite{ id = 950, name = 'Elder', portrait = -1, area = area1 }
        npc.lastTalkedToId = p1.m_id
        tokens['CHARNAME'] = 'MainThief'

        local dlg = makeDialog('DELDER', p1.m_id)
        CIPDLG_BeforeStartDialog(dlg.__ptr, npc.__ptr, worldObj.__ptr)

        local startCond = makeCondition({ makeTrigger{ tid = 0x400C, spec0 = 27, specID = 207 } })
        local pendingUd = { __ptr = 0x79000000, __utype = 'CTypedPtrList<CPtrList,CAITrigger*>' }
        ud_registry[pendingUd.__ptr] = pendingUd

        local res = CIPDLG_AfterStartHold(startCond.__ptr, pendingUd.__ptr, npc.__ptr, dlg.__ptr, 0)
        flushMailbox()
        assert(res == 1)
        assert(dlg.m_characterIndex == p2.m_id)
        assert(npc.lastTalkedToId == p2.m_id)
        assert(tokens['GABBER'] == 'LadyPaladin')
        assert(tokens['GIRLBOY'] == 'girl')
        assert(tokens['CHARNAME'] == 'MainThief')
    """)


def _iter_dlg_conditions_from_game(game_dir: Path):
    """Read-only binary .DLG trigger string extractor (override taking precedence over chitin.key)."""
    import re
    key_path = game_dir / "chitin.key"
    if not key_path.is_file():
        return
    kd = key_path.read_bytes()
    num_bif, num_res, bif_off, res_off = struct.unpack_from("<IIII", kd, 8)
    bifs = []
    for i in range(num_bif):
        _, noff, nlen, _ = struct.unpack_from("<IIHH", kd, bif_off + i * 12)
        bifs.append(kd[noff : noff + nlen].split(b"\0", 1)[0].decode("ascii", "replace"))

    seen: set[str] = set()
    dlgs: list[tuple[str, bytes]] = []
    ovr = game_dir / "override"
    if ovr.is_dir():
        for p in sorted(ovr.iterdir()):
            if p.is_file() and p.suffix.lower() == ".dlg":
                name = p.stem.upper()
                seen.add(name)
                dlgs.append((name, p.read_bytes()))

    bif_cache: dict[int, bytes] = {}
    for i in range(num_res):
        rname, rtype, rloc = struct.unpack_from("<8sHI", kd, res_off + i * 14)
        if rtype != 0x03F3:
            continue
        name = rname.split(b"\0", 1)[0].decode("ascii", "replace").upper()
        if name in seen:
            continue
        seen.add(name)
        bidx, ridx = rloc >> 20, rloc & 0xFFFFF
        if bidx not in bif_cache:
            rel = bifs[bidx].replace("\\", "/")
            bp = game_dir / rel
            if not bp.is_file():
                bp = game_dir / "data" / Path(rel).name
            if not bp.is_file():
                continue
            bif_cache[bidx] = bp.read_bytes()
        bd = bif_cache[bidx]
        if bd[:8] != b"BIFFV1  ":
            continue
        _, _, tbl_off = struct.unpack_from("<III", bd, 8)
        _, roff, rsz, _, _ = struct.unpack_from("<IIIHH", bd, tbl_off + ridx * 16)
        dlgs.append((name, bd[roff : roff + rsz]))

    ckr_hint = re.compile(r"\b(Class|Kit|Race|ClassLevel|OriginalClass)", re.IGNORECASE)
    tok_re = re.compile(r"(!?[A-Za-z0-9_]+)\s*\(((?:[^()]|\([^()]*\))*)\)")
    non_ckr_sampled = 0
    for resref, data in dlgs:
        if len(data) < 0x30 or data[:8] != b"DLG V1.0":
            continue
        _, _, _, _, st_off, st_cnt, tr_off, tr_cnt = struct.unpack_from("<IIIIIIII", data, 8)
        for cnt, off in ((st_cnt, st_off), (tr_cnt, tr_off)):
            for idx in range(cnt):
                if off + (idx + 1) * 8 > len(data):
                    break
                soff, slen = struct.unpack_from("<II", data, off + idx * 8)
                txt = data[soff : soff + slen].decode("latin-1", "replace")
                if not ckr_hint.search(txt):
                    if non_ckr_sampled >= 200:
                        continue
                    non_ckr_sampled += 1
                calls = [(m.group(1), [a.strip() for a in m.group(2).split(",")]) for m in tok_re.finditer(txt)]
                if calls:
                    yield resref, calls


def test_real_modded_iwdee_dlg_corpus_classification() -> None:
    """Feed real modded IWD:EE DLG conditions through M_CIPDLG.lua's analyzeCondition if snapshot exists."""
    if IWD_MODDED_DIR is None or not (IWD_MODDED_DIR / "override").is_dir():
        pytest.skip("set IWD_MODDED_DIR to a modded IWD:EE game directory to run DLG corpus check")
    override_dir = IWD_MODDED_DIR / "override"

    tid_map = {
        "class": 0x400C,
        "race": 0x4017,
        "kit": 0x40BB,
        "originalclass": 0x40EA,
        "classlevel": 0x40FD,
        "classlevelgt": 0x40FE,
        "classlevellt": 0x40FF,
        "or": 0x4089,
        "nexttriggerobject": 0x40E0,
    }
    obj_map = {
        "myself": 1,
        "lasttalkedtoby": 19,
        "lasttalkedtoby(myself)": 19,
        "protagonist": 27,
        "player1": 21,
        "player2": 22,
        "player3": 23,
        "player4": 24,
        "player5": 25,
        "player6": 26,
    }

    r = make_env("lua52")
    make_trig = r.lua.globals()[b"makeTrigger"]
    make_cond = r.lua.globals()[b"makeCondition"]
    analyze = r.state[b"analyzeCondition"]

    checked_ckr = 0
    mode_counts: dict[bytes, int] = {}

    for resref, calls in _iter_dlg_conditions_from_game(IWD_MODDED_DIR):
        # Skip joined-companion J/B/P files except L#INAJ where we specifically test ICT!
        is_joined_dlg = resref.startswith(("L#", "BC", "CD")) and resref.endswith(("J", "B", "P"))
        trigs_lua = r.lua.table()
        t_idx = 1
        has_speaker_ckr = False
        for fn, args in calls:
            neg = fn.startswith("!")
            base_fn = (fn[1:] if neg else fn).lower()
            tid = tid_map.get(base_fn, 0x400F)
            first_arg = args[0].lower() if args else ""
            spec0 = 0
            name_str = b""
            ea_val = 0
            spec_id = 0
            if tid == 0x4089 and first_arg.isdigit():
                spec_id = int(first_arg)
            elif first_arg in obj_map:
                spec0 = obj_map[first_arg]
                if len(args) > 1:
                    spec_id = abs(hash(args[1].upper())) % 10000 + 1
            elif first_arg.startswith("["):
                ea_val = 30
            elif first_arg.startswith('"'):
                if tid != 0x400F:
                    name_str = first_arg.strip('"').encode("latin-1")

            if tid in (0x400C, 0x4017, 0x40BB, 0x40EA, 0x40FD, 0x40FE, 0x40FF):
                if spec0 in (19, 27) or (spec0 == 21 and not is_joined_dlg) or (resref == "DTIERNON" and 21 <= spec0 <= 26):
                    has_speaker_ckr = True

            trigs_lua[t_idx] = make_trig(r.lua.table_from({
                b"tid": tid,
                b"neg": neg,
                b"spec0": spec0,
                b"specID": spec_id,
                b"name": name_str,
                b"ea": ea_val,
            }))
            t_idx += 1

        cond = make_cond(trigs_lua)
        info = analyze(cond, resref.encode("ascii"), is_joined_dlg)
        mode = info[b"mode"]
        if has_speaker_ckr:
            checked_ckr += 1
            assert mode in (b"POSITIVE_ANY", b"NEGATIVE_FALLBACK_ALL", b"NEGATIVE_BLOCK_EXCEPTION_ANY"), (resref, calls, mode)
            if resref in ("DALBION", "L#INAJ", "DVEXING") and mode != b"POSITIVE_ANY":
                assert mode == b"NEGATIVE_BLOCK_EXCEPTION_ANY", (resref, calls)
            mode_counts[mode] = mode_counts.get(mode, 0) + 1
        else:
            assert mode == b"NONE", (resref, calls, mode)

    assert checked_ckr >= 450, f"expected >=450 real world CKR conditions, got {checked_ckr}"
    assert mode_counts.get(b"POSITIVE_ANY", 0) >= 350
    assert mode_counts.get(b"NEGATIVE_FALLBACK_ALL", 0) >= 70
    assert mode_counts.get(b"NEGATIVE_BLOCK_EXCEPTION_ANY", 0) >= 5


@pytest.mark.parametrize("runtime", ("lua52", "luajit21"))
def test_live_toggle_controls_session_and_preserves_orig_results(runtime: str) -> None:
    r = make_env(runtime)
    r.lua.execute(rb"""
        local iniStore = {}
        Infinity_GetINIValue = function(sec, key, def)
            local s = iniStore[sec]
            if s and s[key] ~= nil then return s[key] end
            return def
        end
        Infinity_SetINIValue = function(sec, key, val)
            iniStore[sec] = iniStore[sec] or {}
            iniStore[sec][key] = val
        end

        assert(CZIwdPartyDialog.isEnabled() == true)

        local area1 = makeArea('AR1000')
        local p1 = makeSprite{ id = 1, name = 'Fighter', portrait = 0, class = 2, race = 1, area = area1 }
        local p2 = makeSprite{ id = 2, name = 'Bard', portrait = 1, class = 5, race = 1, area = area1 }
        local npc = makeSprite{ id = 10, name = 'NPC', portrait = -1, area = area1 }
        npc.lastTalkedToId = p1.m_id
        local dlg = makeDialog('DARUNDEL', p1.m_id)
        local repBard = makeReply{
            cond = makeCondition({ makeTrigger{ tid = 0x400C, spec0 = 27, specID = 206 } }),
            strref = 900,
        }

        -- Disable live: INI persisted, next dialog leaves session inactive and returns origResult unchanged.
        assert(CZIwdPartyDialog.setEnabled(0) == false)
        assert(iniStore['Chriz IWD Party Dialog']['Party Wide Dialogue Checks'] == 0)
        assert(CZIwdPartyDialog.isEnabled() == false)

        CIPDLG_BeforeStartDialog(dlg.__ptr, npc.__ptr, worldObj.__ptr)
        assert(CZIwdPartyDialog.session.active == false)
        assert(CIPDLG_AfterReplyHold(repBard.__ptr, npc.__ptr, 3, 0) == 0)
        assert(CIPDLG_AfterReplyHold(repBard.__ptr, npc.__ptr, 3, 1) == 1)

        -- Re-enable live: INI persisted, next dialog resumes party-wide checks.
        assert(CZIwdPartyDialog.setEnabled(1) == true)
        assert(iniStore['Chriz IWD Party Dialog']['Party Wide Dialogue Checks'] == 1)
        CIPDLG_BeforeStartDialog(dlg.__ptr, npc.__ptr, worldObj.__ptr)
        assert(CZIwdPartyDialog.session.active == true)
        assert(CIPDLG_AfterReplyHold(repBard.__ptr, npc.__ptr, 3, 0) == 1)
        assert(CZIwdPartyDialog.session.replyWinners[repBard.__ptr] == p2.m_id)

        -- Reload preference from INI.
        iniStore['Chriz IWD Party Dialog']['Party Wide Dialogue Checks'] = 0
        CZIwdPartyDialog.loadConfigFromINI()
        assert(CZIwdPartyDialog.isEnabled() == false)
    """)


@pytest.mark.parametrize("runtime", ("lua52", "luajit21"))
def test_options_hub_registration_and_de_en_strings(runtime: str) -> None:
    for lang, expected_tab in ((b"en_US", b"Party Dialogue"), (b"de_DE", b"Gruppen-Dialoge")):
        env = Runtime(runtime=runtime)
        env.lua.globals()[b"testLang"] = lang
        env.lua.execute(rb"""
            registeredOpts = {}
            addedTabs = {}
            iniValues = { ['Chriz IWD Party Dialog'] = { ['Party Wide Dialogue Checks'] = 0 } }
            Infinity_GetINIString = function(sec, key, def)
                if sec == 'Language' and key == 'Text' then return testLang end
                return def
            end
            Infinity_GetINIValue = function(sec, key, def)
                local s = iniValues[sec]
                if s and s[key] ~= nil then return s[key] end
                return def
            end
            Infinity_SetINIValue = function(sec, key, val)
                iniValues[sec] = iniValues[sec] or {}
                iniValues[sec][key] = val
            end
            local function mkCls()
                return { new = function(cfg) return cfg or {} end }
            end
            EEex_Options_Option = mkCls()
            EEex_Options_DisplayEntry = mkCls()
            EEex_Options_ToggleType = mkCls()
            EEex_Options_ToggleWidget = mkCls()
            EEex_Options_ClampedAccessor = mkCls()
            EEex_Options_NumberLuaStorage = mkCls()
            EEex_Options_Register = function(id, cfg)
                local val = (cfg.storage and Infinity_GetINIValue(cfg.storage.section, cfg.storage.key, cfg.default))
                if val == nil then val = cfg.default end
                local opt = {
                    cfg = cfg,
                    val = val,
                    get = function(self) return self.val end,
                    set = function(self, v)
                        self.val = v
                        if cfg.storage then Infinity_SetINIValue(cfg.storage.section, cfg.storage.key, v) end
                        if cfg.onChange then cfg.onChange(self) end
                    end,
                }
                registeredOpts[id] = opt
                return opt
            end
            EEex_Options_AddTab = function(label, provider)
                addedTabs[#addedTabs + 1] = { label = label, provider = provider }
            end
        """)
        env.run()
        env.lua.execute(b"for _, fn in ipairs(Meter.allInitListeners or {Meter.listener}) do fn() end")
        assert env.lua.globals()[b"CZIwdPartyDialog"][b"isEnabled"]() is False
        assert env.lua.globals()[b"uiStrings"][b"CIPDLG_TabTitle"] == expected_tab
        assert env.lua.globals()[b"CZQoL_Options"][b"sections"][1][b"id"] == b"chriz_iwd_party_dialog"
        assert env.lua.globals()[b"registeredOpts"][b"CIPDLG_Enabled"] is not None
        env.lua.execute(b"registeredOpts['CIPDLG_Enabled']:set(1)")
        assert env.lua.globals()[b"CZIwdPartyDialog"][b"isEnabled"]() is True
        assert env.lua.globals()[b"iniValues"][b"Chriz IWD Party Dialog"][b"Party Wide Dialogue Checks"] == 1
        # Verify hub tab provider returns entries
        assert len(env.lua.globals()[b"addedTabs"]) == 1 or env.lua.globals()[b"CZQoL_Options"][b"tabQueued"] is True
        groups = env.lua.globals()[b"CZQoL_Options"][b"sections"][1][b"provider"]()
        assert groups[1][1][b"optionID"] == b"CIPDLG_Enabled"
