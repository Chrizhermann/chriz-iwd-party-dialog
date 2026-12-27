-- Chriz IWD Party Dialog 0.2.0. Windows x64, IWD:EE 2.7.3.0, EEex.
-- Evaluates world/quest dialogue Class, Kit, ClassLevel*, OriginalClass, and Race checks across all
-- living party members in the current area, deduplicates identical multi-check replies, and switches
-- the active dialogue speaker and tokens (<GABBER>, <RACE>, <CLASS>, <PRO_*>, etc.) cleanly.

local CTX_BYTES = 0x40 -- 8 x uint64 mailbox (SetDialogTokens, UpdateTokens, worldPtr, gamePtr, spritePtr, restoreCharname, origWorldEndDialog, reserved1)
local STATE_REALLY_DEAD = 0xFC0

local CKR_TRIGGERS = {
    [0x400C] = true, -- Class
    [0x4017] = true, -- Race
    [0x40BB] = true, -- Kit
    [0x40EA] = true, -- OriginalClass
    [0x40FD] = true, -- ClassLevel
    [0x40FE] = true, -- ClassLevelGT
    [0x40FF] = true, -- ClassLevelLT
}

local BLOCKING_EXCEPTION_DLGS = {
    ['DALBION'] = true, -- Paladin normally loses peaceful/healer replies and is forced into combat
    ['L#INAJ']  = true, -- Companion INTERJECT_COPY_TRANS copy of DALBION State 0
    ['DVEXING'] = true, -- Blackguard normally cannot accept Vexed Armor quest (Vexed_Quest=1)
}

local INI_SECTION = 'Chriz IWD Party Dialog'
local INI_KEY = 'Party Wide Dialogue Checks'

CZIwdPartyDialog = CZIwdPartyDialog or { status = 'not initialized' }
local state = CZIwdPartyDialog
if state.queued then return end
state.queued = true

state.config = state.config or { enabled = 1 }
if state.config.enabled == nil then state.config.enabled = 1 end

local function normalizeFlag(val, defaultVal)
    if val == nil then return defaultVal end
    if type(val) == 'boolean' then return val and 1 or 0 end
    local num = tonumber(val)
    if num == nil then return defaultVal end
    return (num ~= 0) and 1 or 0
end

local function isEnabled()
    return normalizeFlag(state.config and state.config.enabled, 1) ~= 0
end
state.isEnabled = isEnabled

local function loadConfigFromINI()
    if type(Infinity_GetINIValue) ~= 'function' then return end
    local ok, val = pcall(Infinity_GetINIValue, INI_SECTION, INI_KEY, 1)
    if ok and val ~= nil then
        state.config.enabled = normalizeFlag(val, 1)
    end
end
state.loadConfigFromINI = loadConfigFromINI

local function syncConfigFromOptions()
    local opt = state._options and state._options.enabled or nil
    if opt and type(opt.get) == 'function' then
        local ok, val = pcall(function() return opt:get() end)
        if ok and val ~= nil then
            state.config.enabled = normalizeFlag(val, 1)
            return
        end
    end
    loadConfigFromINI()
end
state.syncConfigFromOptions = syncConfigFromOptions

local syncingOption = false
local function setEnabled(val, skipPersist)
    local num = normalizeFlag(val, 1)
    state.config.enabled = num
    if not skipPersist and type(Infinity_SetINIValue) == 'function' then
        pcall(Infinity_SetINIValue, INI_SECTION, INI_KEY, num)
    end
    local opt = state._options and state._options.enabled or nil
    if not syncingOption and opt and type(opt.set) == 'function' then
        local okGet, cur = false, nil
        if type(opt.get) == 'function' then
            okGet, cur = pcall(function() return opt:get() end)
        end
        if not okGet or normalizeFlag(cur, -1) ~= num then
            syncingOption = true
            pcall(function() opt:set(num) end)
            syncingOption = false
        end
    end
    return num == 1
end
state.setEnabled = setEnabled

local UI_STRINGS = {
    en = {
        tab_standalone = 'Party Dialogue',
        tab_shared = 'Chriz QoL',
        header = 'Party Dialogue',
        header_desc = 'Controls party-wide class, kit, and race checks during world and quest dialogues (IWD:EE).',
        enabled_label = 'Party-Wide Class, Kit & Race Dialogue Checks',
        enabled_desc = 'When enabled, world and quest dialogues check all living party members in the same area for class, kit, class level, original class, and race options, and let the matching member speak. Companion personal talks always stay on Player1. Changes apply starting with the next dialogue.',
    },
    de = {
        tab_standalone = 'Gruppen-Dialoge',
        tab_shared = 'Chriz QoL',
        header = 'Gruppen-Dialoge',
        header_desc = 'Steuert gruppenweite Klassen-, Kit- und Rassen-Pr\195\188fungen in Welt- und Quest-Dialogen (IWD:EE).',
        enabled_label = 'Gruppenweite Klassen-, Kit- & Rassen-Dialoge',
        enabled_desc = 'Pr\195\188ft in Welt- und Quest-Dialogen alle lebenden Gruppenmitglieder in derselben Karte auf Klassen-, Kit-, Stufen- und Rassen-Optionen und l\195\164sst das passende Mitglied sprechen. Pers\195\182nliche Begleiter-Dialoge bleiben immer bei Player1. \195\132nderungen greifen ab dem n\195\164chsten Dialog.',
    },
}

local function detectLang()
    if type(Infinity_GetINIString) == 'function' then
        local ok, lang = pcall(Infinity_GetINIString, 'Language', 'Text', 'en_US')
        if ok and type(lang) == 'string' and lang:sub(1, 2):lower() == 'de' then
            return 'de'
        end
    end
    return 'en'
end

local function localize(key)
    local pack = UI_STRINGS[detectLang()] or UI_STRINGS.en
    return pack[key] or UI_STRINGS.en[key] or key
end

local function populateUiStrings()
    _G.uiStrings = _G.uiStrings or {}
    local u = _G.uiStrings
    u.CZQoL_TabTitle = localize('tab_shared')
    u.CIPDLG_TabTitle = localize('tab_standalone')
    u.CIPDLG_Header = localize('header')
    u.CIPDLG_Header_Desc = localize('header_desc')
    u.CIPDLG_Enabled = localize('enabled_label')
    u.CIPDLG_Enabled_Desc = localize('enabled_desc')
end

local function buildDisplayEntries()
    if not (EEex_Options_DisplayEntry and EEex_Options_ToggleWidget) then return {} end
    return {
        {
            EEex_Options_DisplayEntry.new({
                ['optionID'] = 'CIPDLG_Enabled',
                ['label'] = 'CIPDLG_Enabled',
                ['description'] = 'CIPDLG_Enabled_Desc',
                ['widget'] = EEex_Options_ToggleWidget.new(),
            }),
        },
    }
end

local function registerSharedQoLSection(section)
    _G.CZQoL_Options = _G.CZQoL_Options or { sections = {}, tabQueued = false }
    local hub = _G.CZQoL_Options

    local replaced = false
    for i = 1, #hub.sections do
        if hub.sections[i].id == section.id then
            hub.sections[i] = section
            replaced = true
            break
        end
    end
    if not replaced then
        hub.sections[#hub.sections + 1] = section
    end

    if not hub.tabQueued and type(EEex_Options_AddTab) == 'function' then
        hub.tabQueued = true
        local function flushHubTab()
            if hub.tabAdded then return end
            hub.tabAdded = true
            populateUiStrings()
            local tabLabel = (#hub.sections == 1 and hub.sections[1].standaloneLabel) or 'CZQoL_TabTitle'
            EEex_Options_AddTab(tabLabel, function()
                local flat = {}
                for i = 1, #hub.sections do
                    local ok, secGroups = pcall(hub.sections[i].provider)
                    if ok and type(secGroups) == 'table' then
                        for g = 1, #secGroups do
                            local grp = secGroups[g]
                            if type(grp) == 'table' then
                                for e = 1, #grp do
                                    flat[#flat + 1] = grp[e]
                                end
                            end
                        end
                    end
                end
                local groups, cur = {}, {}
                for i = 1, #flat do
                    cur[#cur + 1] = flat[i]
                    if #cur >= 8 then
                        groups[#groups + 1] = cur
                        cur = {}
                    end
                end
                if #cur > 0 then groups[#groups + 1] = cur end
                return groups
            end)
        end
        if type(EEex_GameState_AddInitializedListener) == 'function' then
            EEex_GameState_AddInitializedListener(flushHubTab)
        else
            flushHubTab()
        end
    end
end

local function registerOptions()
    populateUiStrings()

    if type(EEex_Menu_AddTranslationLoadedListener) == 'function' then
        pcall(EEex_Menu_AddTranslationLoadedListener, populateUiStrings)
    end
    if type(EEex_Menu_AddAfterMainFileLoadedListener) == 'function' then
        pcall(EEex_Menu_AddAfterMainFileLoadedListener, function()
            populateUiStrings()
            syncConfigFromOptions()
        end)
    end

    if not (EEex_Options_Register and EEex_Options_Option and EEex_Options_DisplayEntry
        and EEex_Options_ToggleType and EEex_Options_ToggleWidget
        and EEex_Options_ClampedAccessor and EEex_Options_NumberLuaStorage) then
        loadConfigFromINI()
        return
    end

    state._options = state._options or {}
    local opt = EEex_Options_Register('CIPDLG_Enabled', EEex_Options_Option.new({
        ['default'] = 1,
        ['type'] = EEex_Options_ToggleType.new(),
        ['accessor'] = EEex_Options_ClampedAccessor.new({ ['min'] = 0, ['max'] = 1 }),
        ['storage'] = EEex_Options_NumberLuaStorage.new({
            ['section'] = INI_SECTION,
            ['key'] = INI_KEY,
        }),
        ['onChange'] = function(self)
            if syncingOption then return end
            local ok, val = pcall(function() return self:get() end)
            if ok and val ~= nil then
                state.config.enabled = normalizeFlag(val, 1)
            end
        end,
    }))
    state._options.enabled = opt
    syncConfigFromOptions()

    registerSharedQoLSection({
        id = 'chriz_iwd_party_dialog',
        standaloneLabel = 'CIPDLG_TabTitle',
        provider = buildDisplayEntries,
    })
end

local session = {
    active = false,
    worldPtr = 0,
    dialogPtr = 0,
    initialGabberId = -1,
    activeGabberId = -1,
    previewGabberId = -1,
    player1Id = -1,
    player1Name = '',
    curSpeakerId = -1,
    seenReplyKeys = {},
    replyWinners = {},
}
state.session = session

local function resetSession()
    session.active = false
    session.worldPtr = 0
    session.dialogPtr = 0
    session.initialGabberId = -1
    session.activeGabberId = -1
    session.previewGabberId = -1
    session.player1Id = -1
    session.player1Name = ''
    session.curSpeakerId = -1
    session.seenReplyKeys = {}
    session.replyWinners = {}
end
state.resetSession = resetSession

local function log(message)
    state.status = message
    if state.logged then return end
    state.logged = true
    message = message:gsub('[\r\n]+', ' ')
    if io and io.open then
        local f = io.open('chriz_iwd_party_dialog.log', 'a')
        if f then
            f:write('Chriz IWD Party Dialog: ' .. message .. '\n')
            f:close()
            return
        end
    end
    print('Chriz IWD Party Dialog: ' .. message) -- engine log only; never an in-game notice
end

local function bytes(hex)
    return (hex:gsub('%x%x', function(pair) return string.char(tonumber(pair, 16)) end))
end

local function signed32(v)
    v = v % 0x100000000
    return v >= 0x80000000 and v - 0x100000000 or v
end

local function readU64(address)
    local value = 0
    for i = 0, 7 do
        value = value + (EEex_Read8(address + i) % 256) * (256 ^ i)
    end
    return value
end

local function writeU64(address, value)
    value = value or 0
    for i = 0, 7 do
        local b = math.floor(value / 256 ^ i) % 256
        EEex_Write8(address + i, b >= 128 and b - 256 or b)
    end
end

local function readCString(cstr)
    if cstr == nil then return '' end
    if type(cstr) == 'string' then return cstr end
    if cstr.m_pchData and cstr.m_pchData.get then
        return cstr.m_pchData:get() or ''
    end
    if cstr.get then
        return cstr:get() or ''
    end
    return ''
end

local function writeCString(cstr, newText)
    if cstr == nil then return false end
    if cstr.SetFromChars then
        cstr:SetFromChars(newText)
        return true
    end
    if cstr.AssignmentOperator_Overload_String then
        cstr:AssignmentOperator_Overload_String(newText)
        return true
    end
    if cstr.set then
        cstr:set(newText)
        return true
    end
    return false
end

local function readResRef(resref)
    if resref == nil then return '' end
    if type(resref) == 'string' then return resref end
    if resref.get then return resref:get() or '' end
    return ''
end

local function getSpriteById(objId)
    if not objId or objId == -1 then return nil end
    if not EEex_GameObject_Get then return nil end
    local obj = EEex_GameObject_Get(objId)
    if not obj then return nil end
    if EEex_GameObject_IsSprite and not EEex_GameObject_IsSprite(obj) then return nil end
    return obj
end

local function getSpriteName(sprite)
    if not sprite then return '' end
    if EEex_Sprite_GetName then return EEex_Sprite_GetName(sprite) or '' end
    if sprite.getName then return sprite:getName() or '' end
    return ''
end

local function getSpriteState(sprite)
    if not sprite then return STATE_REALLY_DEAD end
    if EEex_Sprite_GetState then return EEex_Sprite_GetState(sprite) or 0 end
    if sprite.getActiveStats then
        local st = sprite:getActiveStats()
        if st and st.m_generalState then return st.m_generalState end
    end
    return 0
end

local function isLivingSprite(sprite)
    if not sprite then return false end
    return EEex_BAnd(getSpriteState(sprite), STATE_REALLY_DEAD) == 0
end

local function getPortraitIndex(sprite)
    if not sprite then return -1 end
    if EEex_Sprite_GetPortraitIndex then return EEex_Sprite_GetPortraitIndex(sprite) end
    if sprite.getPortraitIndex then return sprite:getPortraitIndex() end
    return -1
end

local function sameArea(spriteA, spriteB)
    if not spriteA or not spriteB then return false end
    local pAreaA = spriteA.m_pArea
    local pAreaB = spriteB.m_pArea
    if pAreaA ~= nil or pAreaB ~= nil then
        if pAreaA == nil or pAreaB == nil then return false end
        if EEex_UDToPtr then
            local okA, ptrA = pcall(EEex_UDToPtr, pAreaA)
            local okB, ptrB = pcall(EEex_UDToPtr, pAreaB)
            if okA and okB and type(ptrA) == 'number' and type(ptrB) == 'number' then
                return ptrA ~= 0 and ptrA == ptrB
            end
        end
        if pAreaA == pAreaB then return true end
        local resA = readResRef(pAreaA.m_resref)
        local resB = readResRef(pAreaB.m_resref)
        return resA ~= '' and resA == resB
    end
    local curA = readResRef(spriteA.m_currentArea)
    local curB = readResRef(spriteB.m_currentArea)
    return curA ~= '' and curA == curB
end

local function getGamePtr()
    if EngineGlobals and EngineGlobals.g_pBaldurChitin then
        local game = EngineGlobals.g_pBaldurChitin.m_pObjectGame
        if game and EEex_UDToPtr then
            local ok, ptr = pcall(EEex_UDToPtr, game)
            if ok and type(ptr) == 'number' then return ptr end
        end
    end
    return 0
end

local function spriteToPtr(sprite)
    if not sprite or not EEex_UDToPtr then return 0 end
    local ok, ptr = pcall(EEex_UDToPtr, sprite)
    return (ok and type(ptr) == 'number') and ptr or 0
end

local function queueTokens(sprite, includeProTokens)
    local ctxPtr = state.ctxPtr
    if not ctxPtr or ctxPtr == 0 or not sprite then return end
    local sPtr = spriteToPtr(sprite)
    if sPtr == 0 then return end
    if session.worldPtr ~= 0 then
        writeU64(ctxPtr + 0x10, session.worldPtr)
    end
    if includeProTokens then
        local gPtr = getGamePtr()
        if gPtr ~= 0 then
            writeU64(ctxPtr + 0x18, gPtr)
            local keepCharname = (session.active and session.player1Id ~= -1 and sprite.m_id ~= session.player1Id and session.player1Name ~= '') and 1 or 0
            writeU64(ctxPtr + 0x28, keepCharname)
        end
    end
    writeU64(ctxPtr + 0x20, sPtr)
end

local function setNpcLastTalkedTo(speaker, winnerSprite)
    if not speaker or not winnerSprite then return end
    if getPortraitIndex(speaker) ~= -1 then return end
    if speaker.m_lTalkedTo and speaker.m_lTalkedTo.Set and winnerSprite.virtual_GetAIType then
        local aiType = winnerSprite:virtual_GetAIType()
        speaker.m_lTalkedTo:Set(aiType)
        if speaker.m_lTalkedToSent and speaker.m_lTalkedToSent.Set then
            speaker.m_lTalkedToSent:Set(aiType)
        end
    end
end

local function getCurrentDialogResref()
    if session.dialogPtr == 0 or not EEex_PtrToUD then return '' end
    local ok, dialog = pcall(EEex_PtrToUD, session.dialogPtr, 'CGameDialogSprite')
    if not ok or not dialog then return '' end
    return string.upper(readResRef(dialog.m_file))
end

local function getLivingPartyCandidates(speaker)
    local out = {}
    local seen = {}

    local function tryAdd(p)
        if p and p.m_id and not seen[p.m_id] and getPortraitIndex(p) ~= -1 and isLivingSprite(p) and sameArea(p, speaker) then
            seen[p.m_id] = true
            out[#out + 1] = p
        end
    end

    if session.activeGabberId ~= -1 then
        tryAdd(getSpriteById(session.activeGabberId))
    end
    if EEex_Sprite_GetInPortrait then
        for slot = 0, 5 do
            tryAdd(EEex_Sprite_GetInPortrait(slot))
        end
    end
    return out
end
state.getLivingPartyCandidates = getLivingPartyCandidates

local function getSimpleObjectSpec0(aiType)
    if not aiType or not aiType.m_SpecialCase then return nil end
    if readCString(aiType.m_name) ~= '' then return nil end
    if (aiType.m_SpecialCase:get(1) or 0) ~= 0 then return nil end
    if (aiType.m_EnemyAlly or 0) ~= 0 or (aiType.m_General or 0) ~= 0
        or (aiType.m_Race or 0) ~= 0 or (aiType.m_Class or 0) ~= 0
        or (aiType.m_Specifics or 0) ~= 0 or (aiType.m_Gender or 0) ~= 0
        or (aiType.m_Alignment or 0) ~= 0
    then
        return nil
    end
    if (aiType.m_Instance or 0) > 0 then return nil end
    return aiType.m_SpecialCase:get(0) or 0
end

local function iterateTriggers(cond, fn)
    if not cond or not cond.m_triggerList then return end
    if EEex_Utility_IterateCPtrList then
        EEex_Utility_IterateCPtrList(cond.m_triggerList, fn)
    elseif type(cond.m_triggerList) == 'table' then
        for _, trig in ipairs(cond.m_triggerList) do
            if fn(trig) then break end
        end
    end
end

local function analyzeCondition(cond, dlgResrefUpper, speakerIsPartyMember)
    local rawItems = {}
    local hasExplicitPlayer2To6 = false
    local skipNextObject = false

    iterateTriggers(cond, function(trig)
        local tid = trig.m_triggerID or 0
        if tid == 0x40E0 then -- NextTriggerObject
            skipNextObject = true
            rawItems[#rawItems + 1] = { trig = trig, tid = tid, isNextObj = true }
            return false
        end
        local hasOverride = skipNextObject
        skipNextObject = false
        local spec0 = (not hasOverride) and getSimpleObjectSpec0(trig.m_triggerCause) or nil
        if spec0 and spec0 >= 22 and spec0 <= 26 then
            hasExplicitPlayer2To6 = true
        end
        rawItems[#rawItems + 1] = {
            trig = trig,
            tid = tid,
            negated = EEex_BAnd(trig.m_flags or 0, 1) ~= 0,
            spec0 = spec0,
            specificID = trig.m_specificID or 0,
            specific2 = trig.m_specific2 or 0,
            specific3 = trig.m_specific3 or 0,
        }
        return false
    end)

    local allowPlayer1Ckr = (not speakerIsPartyMember) and (not hasExplicitPlayer2To6)

    local allPlaceholders = {}
    local ckrPlaceholders = {}
    local nonCkrPlaceholders = {}
    local speakingPlaceholders = {} -- 19 (LastTalkedToBy) and 27 (Protagonist) only, for non-CKR follow-ups

    local hasPositiveCkrGroup = false
    local hasAnyCkrGroup = false

    local idx = 1
    local total = #rawItems
    while idx <= total do
        local item = rawItems[idx]
        if item.isNextObj then
            idx = idx + 1
        elseif item.tid == 0x4089 then -- OR(k)
            local k = item.specificID
            local group = {}
            idx = idx + 1
            while #group < k and idx <= total do
                local sub = rawItems[idx]
                idx = idx + 1
                if not sub.isNextObj then
                    group[#group + 1] = sub
                end
            end

            -- Detect DTIERNON-style OR(6) CKR(Player1..Player6, X) so dead/other-area party members do not match.
            local isSixSlotCkr = (#group == 6 and CKR_TRIGGERS[group[1].tid] == true and not group[1].negated)
            if isSixSlotCkr then
                local slotsSeen = {}
                for _, g in ipairs(group) do
                    if g.tid ~= group[1].tid or g.negated
                        or g.specificID ~= group[1].specificID
                        or g.specific2 ~= group[1].specific2
                        or not g.spec0 or g.spec0 < 21 or g.spec0 > 26
                        or slotsSeen[g.spec0]
                    then
                        isSixSlotCkr = false
                        break
                    end
                    slotsSeen[g.spec0] = true
                end
            end

            if isSixSlotCkr then
                hasAnyCkrGroup = true
                hasPositiveCkrGroup = true
                for _, g in ipairs(group) do
                    allPlaceholders[#allPlaceholders + 1] = g.trig
                    ckrPlaceholders[#ckrPlaceholders + 1] = g.trig
                end
            else
                local groupHasCkr = false
                local groupHasNegated = false
                for _, g in ipairs(group) do
                    if g.negated then groupHasNegated = true end
                    local sp = g.spec0
                    local isCkr = CKR_TRIGGERS[g.tid] == true
                    local isSpeakerPh = (sp == 19 or sp == 27 or (allowPlayer1Ckr and sp == 21))
                    if isSpeakerPh then
                        allPlaceholders[#allPlaceholders + 1] = g.trig
                        if isCkr then
                            groupHasCkr = true
                            ckrPlaceholders[#ckrPlaceholders + 1] = g.trig
                        else
                            nonCkrPlaceholders[#nonCkrPlaceholders + 1] = g.trig
                            if sp == 19 or sp == 27 then
                                speakingPlaceholders[#speakingPlaceholders + 1] = g.trig
                            end
                        end
                    end
                end
                if groupHasCkr then
                    hasAnyCkrGroup = true
                    if not groupHasNegated then
                        hasPositiveCkrGroup = true
                    end
                end
            end
        else
            local sp = item.spec0
            local isCkr = CKR_TRIGGERS[item.tid] == true
            local isSpeakerPh = (sp == 19 or sp == 27 or (allowPlayer1Ckr and sp == 21))
            if isSpeakerPh then
                allPlaceholders[#allPlaceholders + 1] = item.trig
                if isCkr then
                    hasAnyCkrGroup = true
                    if not item.negated then
                        hasPositiveCkrGroup = true
                    end
                    ckrPlaceholders[#ckrPlaceholders + 1] = item.trig
                else
                    nonCkrPlaceholders[#nonCkrPlaceholders + 1] = item.trig
                    if sp == 19 or sp == 27 then
                        speakingPlaceholders[#speakingPlaceholders + 1] = item.trig
                    end
                end
            end
            idx = idx + 1
        end
    end

    local mode = 'NONE'
    if hasAnyCkrGroup then
        if hasPositiveCkrGroup then
            mode = 'POSITIVE_ANY'
        elseif BLOCKING_EXCEPTION_DLGS[dlgResrefUpper] then
            mode = 'NEGATIVE_BLOCK_EXCEPTION_ANY'
        else
            mode = 'NEGATIVE_FALLBACK_ALL'
        end
    end

    return {
        mode = mode,
        allPlaceholders = allPlaceholders,
        ckrPlaceholders = ckrPlaceholders,
        nonCkrPlaceholders = nonCkrPlaceholders,
        speakingPlaceholders = speakingPlaceholders,
    }
end
state.analyzeCondition = analyzeCondition

local function holdWithLuaObject(cond, pendingList, speaker, candidateSprite, triggers115, matchObjId, triggers116)
    local saved115 = {}
    for i = 1, #triggers115 do
        local sc = triggers115[i].m_triggerCause.m_SpecialCase
        saved115[i] = sc:get(0)
        sc:set(0, 115) -- EEex_LuaObject
    end

    local saved116 = nil
    local savedAuxMatch = nil
    local auxTbl = nil
    if triggers116 and #triggers116 > 0 and matchObjId and EEex_GetUDAux then
        saved116 = {}
        for i = 1, #triggers116 do
            local sc = triggers116[i].m_triggerCause.m_SpecialCase
            saved116[i] = sc:get(0)
            sc:set(0, 116) -- EEex_MatchObject
        end
        auxTbl = EEex_GetUDAux(speaker)
        if auxTbl then
            savedAuxMatch = auxTbl['EEex_MatchObject']
            auxTbl['EEex_MatchObject'] = matchObjId
        end
    end

    local prevLuaObj = EEex_LuaObject
    EEex_LuaObject = candidateSprite
    local ok, res = pcall(function()
        return cond:Hold(pendingList, speaker)
    end)
    EEex_LuaObject = prevLuaObj

    for i = 1, #triggers115 do
        triggers115[i].m_triggerCause.m_SpecialCase:set(0, saved115[i])
    end
    if saved116 then
        for i = 1, #triggers116 do
            triggers116[i].m_triggerCause.m_SpecialCase:set(0, saved116[i])
        end
        if auxTbl then
            auxTbl['EEex_MatchObject'] = savedAuxMatch
        end
    end

    return ok and (res ~= 0)
end

local function evalConditionForDialog(cond, pendingList, speaker, dlgResrefUpper, origResult)
    local speakerIsParty = (getPortraitIndex(speaker) ~= -1)
    local info = analyzeCondition(cond, dlgResrefUpper or '', speakerIsParty)
    local activeGabber = getSpriteById(session.activeGabberId)

    if info.mode == 'NONE' then
        if activeGabber and session.activeGabberId ~= session.player1Id and #info.speakingPlaceholders > 0 then
            local held = holdWithLuaObject(cond, pendingList, speaker, activeGabber, info.speakingPlaceholders)
            return held, session.activeGabberId, 'NONE'
        end
        return (origResult ~= 0), session.activeGabberId, 'NONE'
    end

    local candidates = getLivingPartyCandidates(speaker)
    if #candidates == 0 then
        return false, nil, info.mode
    end

    if info.mode == 'POSITIVE_ANY' or info.mode == 'NEGATIVE_BLOCK_EXCEPTION_ANY' then
        for _, cand in ipairs(candidates) do
            if holdWithLuaObject(cond, pendingList, speaker, cand, info.allPlaceholders) then
                return true, cand.m_id, info.mode
            end
        end
        return false, nil, info.mode
    end

    -- NEGATIVE_FALLBACK_ALL: non-CKR triggers hold on active speaker; CKR negations must hold for ALL living party members in area.
    local anchor = (activeGabber and isLivingSprite(activeGabber) and sameArea(activeGabber, speaker)) and activeGabber or candidates[1]
    if not holdWithLuaObject(cond, pendingList, speaker, anchor, info.allPlaceholders) then
        return false, nil, info.mode
    end
    for _, cand in ipairs(candidates) do
        if cand.m_id ~= anchor.m_id then
            if not holdWithLuaObject(cond, pendingList, speaker, cand, info.ckrPlaceholders, anchor.m_id, info.nonCkrPlaceholders) then
                return false, nil, info.mode
            end
        end
    end
    return true, anchor.m_id, info.mode
end
state.evalConditionForDialog = evalConditionForDialog

local function buildReplyDedupKey(replyPtr, reply)
    local flags = EEex_BAnd(EEex_Read8(replyPtr) % 256, 0x09) -- bit 0: hasText, bit 3: terminatesDialog
    local strref = reply.m_replyText or 0
    local nextDlg = string.upper(readResRef(reply.m_nextDialog))
    local nextIdx = reply.m_nextEntryIndex or -1
    local resp = readCString(reply.m_responseString):gsub('%s+', ' '):match('^%s*(.-)%s*$') or ''
    return string.format('%d|%d|%s|%d|%s', flags, strref, nextDlg, nextIdx, resp)
end

local function redirectGiveItemProtagonist(replyPtr, reply, winnerId)
    if winnerId == -1 or winnerId == session.player1Id then return end
    if EEex_BAnd(EEex_Read8(replyPtr) % 256, 0x04) == 0 then return end
    if (reply.m_needToParseResponse or 0) == 0 then return end
    local raw = readCString(reply.m_responseString)
    if raw == '' or not raw:find('GiveItemCreate', 1, true) or not raw:find('Protagonist', 1, true) then
        return
    end
    local updated, count = raw:gsub('(GiveItemCreate%s*%(%s*"[^"]*"%s*,%s*)Protagonist(%s*,)', '%1LastTalkedToBy%2')
    if count and count > 0 then
        writeCString(reply.m_responseString, updated)
    end
end

-------------------------
-- Native Hook Entries --
-------------------------

function CIPDLG_RestoreCharname()
    if Infinity_SetToken and session.player1Name ~= '' then
        Infinity_SetToken('CHARNAME', session.player1Name)
    end
end

function CIPDLG_BeforeStartDialog(dialogPtr, speakerPtr, worldPtr)
    resetSession()
    if not isEnabled() then return end
    if not EEex_PtrToUD then return end
    local okSpk, speaker = pcall(EEex_PtrToUD, speakerPtr, 'CGameSprite')
    local okDlg, dialog = pcall(EEex_PtrToUD, dialogPtr, 'CGameDialogSprite')
    if not okSpk or not okDlg or not speaker or not dialog then return end

    -- Personal companion talks (initiated directly with a joined party member) stay strictly on Player1.
    if getPortraitIndex(speaker) ~= -1 then
        return
    end

    local p1 = EEex_Sprite_GetInPortrait and EEex_Sprite_GetInPortrait(0) or nil
    session.active = true
    session.worldPtr = worldPtr or 0
    session.dialogPtr = dialogPtr or 0
    session.initialGabberId = dialog.m_characterIndex or -1
    session.activeGabberId = session.initialGabberId
    session.previewGabberId = session.initialGabberId
    session.curSpeakerId = speaker.m_id or -1
    session.player1Id = p1 and p1.m_id or -1
    session.player1Name = getSpriteName(p1)
end

function CIPDLG_AfterStartHold(condPtr, pendingPtr, speakerPtr, dialogPtr, origResult)
    if not session.active or not EEex_PtrToUD then return origResult end
    local okC, cond = pcall(EEex_PtrToUD, condPtr, 'CAICondition')
    local okP, pending = pcall(EEex_PtrToUD, pendingPtr, 'CTypedPtrList<CPtrList,CAITrigger*>')
    local okS, speaker = pcall(EEex_PtrToUD, speakerPtr, 'CGameSprite')
    local okD, dialog = pcall(EEex_PtrToUD, dialogPtr, 'CGameDialogSprite')
    if not (okC and okP and okS and okD and cond and speaker and dialog) then
        return origResult
    end

    local dlgResref = string.upper(readResRef(dialog.m_file))
    local held, winnerId = evalConditionForDialog(cond, pending, speaker, dlgResref, origResult)
    if not held then return 0 end

    if winnerId and winnerId ~= -1 and winnerId ~= session.activeGabberId then
        local winner = getSpriteById(winnerId)
        if winner then
            session.activeGabberId = winnerId
            session.previewGabberId = winnerId
            dialog.m_characterIndex = winnerId
            setNpcLastTalkedTo(speaker, winner)
            queueTokens(winner, true)
        end
    end
    return 1
end

function CIPDLG_BeforeDisplay(entryPtr, speakerPtr)
    if not session.active then return end
    session.seenReplyKeys = {}
    session.replyWinners = {}
    if not EEex_PtrToUD then return end
    local okS, speaker = pcall(EEex_PtrToUD, speakerPtr, 'CGameSprite')
    if okS and speaker then
        session.curSpeakerId = speaker.m_id or -1
        local activeGabber = getSpriteById(session.activeGabberId)
        if activeGabber then
            setNpcLastTalkedTo(speaker, activeGabber)
            if session.previewGabberId ~= session.activeGabberId then
                session.previewGabberId = session.activeGabberId
                queueTokens(activeGabber, false)
            end
        end
    end
end

function CIPDLG_AfterReplyHold(replyPtr, speakerPtr, loopKind, origResult)
    if not session.active or not EEex_PtrToUD then return origResult end
    local okR, reply = pcall(EEex_PtrToUD, replyPtr, 'CGameDialogReply')
    local okS, speaker = pcall(EEex_PtrToUD, speakerPtr, 'CGameSprite')
    if not (okR and okS and reply and speaker) then return origResult end

    local hasCondition = EEex_BAnd(EEex_Read8(replyPtr) % 256, 0x02) ~= 0
    local held = (origResult ~= 0)
    local winnerId = session.activeGabberId

    if hasCondition then
        local cond = reply.m_condition
        if not cond then
            local okC, c = pcall(EEex_PtrToUD, replyPtr + 0x10, 'CAICondition')
            if okC then cond = c end
        end
        if cond then
            local dlgResref = getCurrentDialogResref()
            held, winnerId = evalConditionForDialog(cond, speaker.m_pendingTriggers, speaker, dlgResref, origResult)
        end
    end

    if not held then
        return 0
    end

    winnerId = (winnerId and winnerId ~= -1) and winnerId or session.activeGabberId

    if loopKind == 3 then
        local dedupKey = buildReplyDedupKey(replyPtr, reply)
        if session.seenReplyKeys[dedupKey] then
            return 0
        end
        session.seenReplyKeys[dedupKey] = true

        if winnerId ~= -1 and session.previewGabberId ~= winnerId then
            local winner = getSpriteById(winnerId)
            if winner then
                session.previewGabberId = winnerId
                queueTokens(winner, false)
            end
        end
    end

    session.replyWinners[replyPtr] = winnerId
    return 1
end

function CIPDLG_AfterDisplay()
    if not session.active then return end
    if session.previewGabberId ~= session.activeGabberId and session.activeGabberId ~= -1 then
        local activeGabber = getSpriteById(session.activeGabberId)
        if activeGabber then
            session.previewGabberId = session.activeGabberId
            queueTokens(activeGabber, false)
        end
    end
end

function CIPDLG_BeforePick(replyPtr, speakerPtr, dialogPtr)
    if not session.active or not EEex_PtrToUD then return end
    local okR, reply = pcall(EEex_PtrToUD, replyPtr, 'CGameDialogReply')
    local okS, speaker = pcall(EEex_PtrToUD, speakerPtr, 'CGameSprite')
    local okD, dialog = pcall(EEex_PtrToUD, dialogPtr, 'CGameDialogSprite')
    if not (okR and okS and okD and reply and speaker and dialog) then return end

    session.dialogPtr = dialogPtr
    local winnerId = session.replyWinners[replyPtr] or session.activeGabberId
    local winner = getSpriteById(winnerId) or getSpriteById(session.activeGabberId)
    if not winner then return end

    winnerId = winner.m_id
    session.activeGabberId = winnerId
    session.previewGabberId = winnerId
    dialog.m_characterIndex = winnerId
    setNpcLastTalkedTo(speaker, winner)
    redirectGiveItemProtagonist(replyPtr, reply, winnerId)
    queueTokens(winner, true)
end

function CIPDLG_AfterEndDialog(worldPtr)
    if not session.active then return end
    if Infinity_IsMenuOnStack then
        local onStack = Infinity_IsMenuOnStack('WORLD_DIALOG')
        if onStack == true or onStack == 1 then
            return
        end
    end
    local wPtr = (worldPtr and worldPtr ~= 0) and worldPtr or session.worldPtr
    local p1 = getSpriteById(session.player1Id) or (EEex_Sprite_GetInPortrait and EEex_Sprite_GetInPortrait(0) or nil)
    resetSession()

    if p1 and state.ctxPtr and state.ctxPtr ~= 0 then
        local sPtr = spriteToPtr(p1)
        if sPtr ~= 0 then
            if wPtr ~= 0 then writeU64(state.ctxPtr + 0x10, wPtr) end
            local gPtr = getGamePtr()
            if gPtr ~= 0 then writeU64(state.ctxPtr + 0x18, gPtr) end
            writeU64(state.ctxPtr + 0x20, sPtr)
            writeU64(state.ctxPtr + 0x28, 0)
        end
    end
end

-------------------------------------
-- PE Verification & Hook Patching --
-------------------------------------

local function install()
    local function read(address, n)
        local parts = {}
        while n > 0 do
            local limit = math.min(n, 1024)
            local part = EEex_ReadLString(address, limit)
            parts[#parts + 1] = part
            address = address + #part
            n = n - #part
            if #part < limit then
                parts[#parts + 1] = '\0'
                address = address + 1
                n = n - 1
            end
        end
        return table.concat(parts)
    end

    local base = EEex_GetImageBase()
    assert(read(base, 2) == 'MZ', 'unsupported executable header')
    local peOffset = EEex_Read32(base + 0x3C)
    assert(peOffset >= 0x40 and peOffset <= 0x800, 'invalid PE header offset')
    local pe = base + peOffset
    assert(read(pe, 4) == 'PE\0\0' and EEex_Read16(pe + 4) % 0x10000 == 0x8664, 'unsupported executable format')
    local count = EEex_Read16(pe + 6)
    local optsize = EEex_Read16(pe + 20)
    assert(count > 0 and count <= 96 and optsize >= 112 and peOffset + 24 + optsize + count * 40 <= 0x1000,
        'invalid executable sections')
    assert(EEex_Read16(pe + 24) == 0x20B, 'unsupported optional header')
    local imageSize = EEex_Read32(pe + 24 + 56)

    local builds = {
        [0x6A18D7E9] = { size = 0x3563000, name = 'IWD:EE 2.7.3.0' },
    }
    local build = builds[EEex_Read32(pe + 8)]
    assert(build and build.size == imageSize, 'unsupported engine build')

    local execSections = {}
    for i = 0, count - 1 do
        local section = pe + 24 + optsize + i * 40
        local size = EEex_Read32(section + 8)
        local rva = EEex_Read32(section + 12)
        if math.floor(EEex_Read32(section + 36) / 0x20000000) % 2 == 1 then
            assert(rva > 0 and size > 0 and rva + size <= imageSize, 'invalid executable section bounds')
            execSections[#execSections + 1] = {
                first = base + rva,
                last = base + rva + size,
                text = read(base + rva, size),
            }
        end
    end

    local function findUnique(label, hex)
        local pat = bytes(hex)
        local hits = {}
        for _, sec in ipairs(execSections) do
            local from = 1
            while true do
                local at = sec.text:find(pat, from, true)
                if not at then break end
                hits[#hits + 1] = { address = sec.first + at - 1, first = sec.first, last = sec.last }
                from = at + 1
            end
        end
        assert(#hits == 1, 'unsupported or modified engine: expected one ' .. label .. ' pattern, found ' .. #hits)
        return hits[1]
    end

    local function resolveCall(callSite, headHex, label)
        assert(EEex_Read8(callSite) % 256 == 0xE8, 'engine layout mismatch at call site ' .. label)
        local expected = bytes(headHex)
        local dest = callSite + 5 + signed32(EEex_Read32(callSite + 1))
        local inExec = false
        for _, sec in ipairs(execSections) do
            if dest >= sec.first and dest + #expected <= sec.last then
                inExec = true
                break
            end
        end
        assert(inExec, 'invalid call target bounds for ' .. label)
        assert(read(dest, #expected) == expected, 'unexpected helper prologue for ' .. label)
        return dest
    end

    local function checkAt(addr, label, hex)
        local expected = bytes(hex)
        assert(read(addr, #expected) == expected,
            'engine layout mismatch in ' .. label)
    end

    local function findCallSite(label, prePlusE8Hex, postHex)
        local hit = findUnique(label, prePlusE8Hex)
        local callSite = hit.address + (#prePlusE8Hex / 2) - 1
        assert(callSite + 5 + (#postHex / 2) <= hit.last, 'invalid call site bounds for ' .. label)
        checkAt(callSite + 5, label, postHex)
        return callSite
    end

    local siteScreenStart   = findCallSite('ScreenStartCall',
        '0048398A080200007505E8A385FEFF498B8FE8070000498BD6E8', '85C00F84B4000000498B')
    local siteStartHold     = findCallSite('StartHoldCall',
        'E874EF2600498D4E2848895C24284D8BC7488D542428E8', '488D4C24288BD8E882EF')
    local siteHandleDisplay = findCallSite('HandleDisplayCall',
        '288B842480000000448BCB448BC589442420488BD6488BCFE8', '488B5C247833C04883C4')
    local siteDisplayHold1  = findCallSite('DisplayHold1',
        '84E1010000F60120488BF90F84D50100004C8B75A0498BD6E8', '85C00F84BA0100006641')
    local siteDisplayHold2  = findCallSite('DisplayHold2',
        'CE488B14C84885D20F84B3010000488BFA488B55A0488BCFE8', '85C00F849C010000488B')
    local siteDisplayHold3  = findCallSite('DisplayHold3',
        '14C84885D20F84930200004C8B75A0488BFA498BD6488BCFE8', '85C00F84720200008B07')
    local siteAsyncPick     = findCallSite('AsyncPickCall',
        'C747600100000083F8FE750433F6EB1A488B4F08488B0CC1E8', '837F6000488BF00F8447')

    -- CScreenWorld::EndDialog entry: EEex UncapFPS may already have placed a 5-byte E9 or 14-byte
    -- FF 25 jump to CScreenWorld::Override_EndDialog at +0, so locate via the invariant body at +18
    -- and chain cleanly through whichever implementation is active at +0.
    local worldEndBodyHit   = findUnique('WorldEndDialogBody',
        '33ED488BF189A998000000488B05C4D737004C8B8010110000')
    local siteWorldEnd      = worldEndBodyHit.address - 18
    assert(siteWorldEnd >= worldEndBodyHit.first, 'invalid call site bounds for WorldEndDialog')

    local fnSetDialogTokens = findUnique('SetDialogTokens',
        '48895C242055574157488BEC4883EC60488B05B11737004833C4488945F8').address
    local fnUpdateTokens    = findUnique('UpdateTokens',
        '405553565741544156488BEC4883EC78488B05511B3D004833C4488945F0').address

    local fnStartDialog   = resolveCall(siteScreenStart,   '48895C24185556574154', 'CGameDialogSprite::StartDialog')
    local fnCondHold      = resolveCall(siteStartHold,     '40535556415441554156', 'CAICondition::Hold')
    local fnEntryDisplay  = resolveCall(siteHandleDisplay, '48895C24205556574154', 'CGameDialogEntry::Display')
    local fnReplyHold1    = resolveCall(siteDisplayHold1,  '48895C24205557415648', 'CGameDialogReply::Hold[1]')
    local fnReplyHold2    = resolveCall(siteDisplayHold2,  '48895C24205557415648', 'CGameDialogReply::Hold[2]')
    local fnReplyHold3    = resolveCall(siteDisplayHold3,  '48895C24205557415648', 'CGameDialogReply::Hold[3]')
    local fnReplyPick     = resolveCall(siteAsyncPick,     '4C8BDC535741564881EC', 'CGameDialogReply::Pick')
    assert(fnReplyHold1 == fnReplyHold2 and fnReplyHold2 == fnReplyHold3, 'inconsistent CGameDialogReply::Hold targets')

    local worldEndOp0 = EEex_Read8(siteWorldEnd) % 256
    local worldEndOp1 = EEex_Read8(siteWorldEnd + 1) % 256
    local prehookedWorldEndDest = nil
    if worldEndOp0 == 0xFF and worldEndOp1 == 0x25 then
        local ptrAddr = siteWorldEnd + 6 + signed32(EEex_Read32(siteWorldEnd + 2))
        prehookedWorldEndDest = readU64(ptrAddr)
        assert(prehookedWorldEndDest >= 0x10000 and prehookedWorldEndDest < 0x800000000000,
            'invalid WorldEndDialog indirect jump target')
    elseif worldEndOp0 == 0xE9 then
        prehookedWorldEndDest = siteWorldEnd + 5 + signed32(EEex_Read32(siteWorldEnd + 1))
        assert(prehookedWorldEndDest >= 0x10000 and prehookedWorldEndDest < 0x800000000000,
            'invalid WorldEndDialog relative jump target')
    else
        checkAt(siteWorldEnd, 'WorldEndDialogPrologue', '405355564883EC30C781D00A000006000000')
    end

    local function addrStr(value)
        return type(value) == 'number' and string.format('%.0f', value) or value
    end

    local ctxPtr = EEex_Malloc(CTX_BYTES)
    assert(type(ctxPtr) == 'number' and ctxPtr >= 0x10000 and ctxPtr < 0x800000000000,
        'failed to allocate party dialog context')

    local plans = nil
    local fnApplyMailbox = nil

    local prepOk, prepErr = pcall(function()
        EEex_Memset(ctxPtr, 0, CTX_BYTES)
        writeU64(ctxPtr + 0x00, fnSetDialogTokens)
        writeU64(ctxPtr + 0x08, fnUpdateTokens)

        local fnOrigWorldEnd = prehookedWorldEndDest
        if not fnOrigWorldEnd then
            fnOrigWorldEnd = EEex_JITNear({
                '.DB 0x40, 0x53, 0x55, 0x56, 0x48, 0x83, 0xEC, 0x30 #ENDL jmp ',
                addrStr(siteWorldEnd + 8), ' #ENDL',
            })
        end
        writeU64(ctxPtr + 0x30, fnOrigWorldEnd)

        fnApplyMailbox = EEex_JITNear(EEex_FlattenTable({
            {[[
                #STACK_MOD(8)
                mov r10, ]], addrStr(ctxPtr), [[ #ENDL
                mov rax, qword ptr ds:[r10+0x10]
                or rax, qword ptr ds:[r10+0x18]
                jnz apply_work
                ret
            apply_work:
                #MAKE_SHADOW_SPACE(80)
                mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)], r12
                mov r12, ]], addrStr(ctxPtr), [[ #ENDL
                mov rcx, qword ptr ds:[r12+0x10]
                test rcx, rcx
                jz check_game_tokens
                mov rdx, qword ptr ds:[r12+0x20]
                mov qword ptr ds:[r12+0x10], 0
                call qword ptr ds:[r12+0x00]
            check_game_tokens:
                mov rcx, qword ptr ds:[r12+0x18]
                test rcx, rcx
                jz check_charname
                mov rdx, qword ptr ds:[r12+0x20]
                mov qword ptr ds:[r12+0x18], 0
                call qword ptr ds:[r12+0x08]
            check_charname:
                mov rcx, qword ptr ds:[r12+0x28]
                test rcx, rcx
                jz mailbox_done
                mov qword ptr ds:[r12+0x28], 0
            ]]},
            EEex_GenLuaCall('CIPDLG_RestoreCharname', { ['labelSuffix'] = '_mbx' }),
            {[[
            call_error_mbx:
            mailbox_done:
                mov r12, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)]
                #DESTROY_SHADOW_SPACE
                ret
            ]]},
        }))

        local function makeScreenStartAsm(afterAddr)
            return EEex_FlattenTable({
                {[[
                    #MAKE_SHADOW_SPACE(112)
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)], rcx
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-16)], rdx
                ]]},
                EEex_GenLuaCall('CIPDLG_BeforeStartDialog', {
                    ['labelSuffix'] = '_ss',
                    ['args'] = {
                        function(off) return { 'mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)] #ENDL mov qword ptr ss:[rsp+#$(1)], rax #ENDL', { off } } end,
                        function(off) return { 'mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-16)] #ENDL mov qword ptr ss:[rsp+#$(1)], rax #ENDL', { off } } end,
                        function(off) return { 'mov qword ptr ss:[rsp+#$(1)], r15 #ENDL', { off } } end,
                    },
                }),
                {[[
                call_error_ss:
                    call ]], addrStr(fnApplyMailbox), [[ #ENDL
                    mov rcx, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)]
                    mov rdx, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-16)]
                    #DESTROY_SHADOW_SPACE
                    call ]], addrStr(fnStartDialog), [[ #ENDL
                    jmp ]], addrStr(afterAddr), [[ #ENDL
                ]]},
            })
        end

        local function makeStartHoldAsm(afterAddr)
            return EEex_FlattenTable({
                {[[
                    #MAKE_SHADOW_SPACE(128)
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)], rcx
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-16)], rdx
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-24)], r8
                    call ]], addrStr(fnCondHold), [[ #ENDL
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-32)], rax
                ]]},
                EEex_GenLuaCall('CIPDLG_AfterStartHold', {
                    ['labelSuffix'] = '_sh',
                    ['args'] = {
                        function(off) return { 'mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)] #ENDL mov qword ptr ss:[rsp+#$(1)], rax #ENDL', { off } } end,
                        function(off) return { 'mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-16)] #ENDL mov qword ptr ss:[rsp+#$(1)], rax #ENDL', { off } } end,
                        function(off) return { 'mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-24)] #ENDL mov qword ptr ss:[rsp+#$(1)], rax #ENDL', { off } } end,
                        function(off) return { 'mov qword ptr ss:[rsp+#$(1)], rdi #ENDL', { off } } end,
                        function(off) return { 'mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-32)] #ENDL mov qword ptr ss:[rsp+#$(1)], rax #ENDL', { off } } end,
                    },
                    ['returnType'] = EEex_LuaCallReturnType.Number,
                }),
                {[[
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-32)], rax
                call_error_sh:
                    call ]], addrStr(fnApplyMailbox), [[ #ENDL
                    mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-32)]
                    #DESTROY_SHADOW_SPACE
                    jmp ]], addrStr(afterAddr), [[ #ENDL
                ]]},
            })
        end

        local function makeHandleDisplayAsm(afterAddr)
            return EEex_FlattenTable({
                {[[
                    #MAKE_SHADOW_SPACE(112)
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)], rcx
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-16)], rdx
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-24)], r8
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-32)], r9
                ]]},
                EEex_GenLuaCall('CIPDLG_BeforeDisplay', {
                    ['labelSuffix'] = '_bd',
                    ['args'] = {
                        function(off) return { 'mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)] #ENDL mov qword ptr ss:[rsp+#$(1)], rax #ENDL', { off } } end,
                        function(off) return { 'mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-16)] #ENDL mov qword ptr ss:[rsp+#$(1)], rax #ENDL', { off } } end,
                    },
                }),
                {[[
                call_error_bd:
                    call ]], addrStr(fnApplyMailbox), [[ #ENDL
                    mov rcx, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)]
                    mov rdx, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-16)]
                    mov r8, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-24)]
                    mov r9, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-32)]
                    #DESTROY_SHADOW_SPACE
                    call ]], addrStr(fnEntryDisplay), [[ #ENDL
                    #MAKE_SHADOW_SPACE(96)
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)], rax
                ]]},
                EEex_GenLuaCall('CIPDLG_AfterDisplay', { ['labelSuffix'] = '_ad' }),
                {[[
                call_error_ad:
                    call ]], addrStr(fnApplyMailbox), [[ #ENDL
                    mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)]
                    #DESTROY_SHADOW_SPACE
                    jmp ]], addrStr(afterAddr), [[ #ENDL
                ]]},
            })
        end

        local function makeReplyHoldAsm(loopKind, suffix, afterAddr)
            return EEex_FlattenTable({
                {[[
                    #MAKE_SHADOW_SPACE(128)
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)], rcx
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-16)], rdx
                    call ]], addrStr(fnReplyHold1), [[ #ENDL
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-24)], rax
                ]]},
                EEex_GenLuaCall('CIPDLG_AfterReplyHold', {
                    ['labelSuffix'] = suffix,
                    ['args'] = {
                        function(off) return { 'mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)] #ENDL mov qword ptr ss:[rsp+#$(1)], rax #ENDL', { off } } end,
                        function(off) return { 'mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-16)] #ENDL mov qword ptr ss:[rsp+#$(1)], rax #ENDL', { off } } end,
                        function(off) return { 'mov qword ptr ss:[rsp+#$(1)], #$(2) #ENDL', { off, loopKind } } end,
                        function(off) return { 'mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-24)] #ENDL mov qword ptr ss:[rsp+#$(1)], rax #ENDL', { off } } end,
                    },
                    ['returnType'] = EEex_LuaCallReturnType.Number,
                }),
                {[[
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-24)], rax
                call_error]], suffix, [[:
                    call ]], addrStr(fnApplyMailbox), [[ #ENDL
                    mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-24)]
                    #DESTROY_SHADOW_SPACE
                    jmp ]], addrStr(afterAddr), [[ #ENDL
                ]]},
            })
        end

        local function makeAsyncPickAsm(afterAddr)
            return EEex_FlattenTable({
                {[[
                    #MAKE_SHADOW_SPACE(112)
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)], rcx
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-16)], rdx
                ]]},
                EEex_GenLuaCall('CIPDLG_BeforePick', {
                    ['labelSuffix'] = '_bp',
                    ['args'] = {
                        function(off) return { 'mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)] #ENDL mov qword ptr ss:[rsp+#$(1)], rax #ENDL', { off } } end,
                        function(off) return { 'mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-16)] #ENDL mov qword ptr ss:[rsp+#$(1)], rax #ENDL', { off } } end,
                        function(off) return { 'mov qword ptr ss:[rsp+#$(1)], rbx #ENDL', { off } } end,
                    },
                }),
                {[[
                call_error_bp:
                    call ]], addrStr(fnApplyMailbox), [[ #ENDL
                    mov rcx, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)]
                    mov rdx, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-16)]
                    #DESTROY_SHADOW_SPACE
                    call ]], addrStr(fnReplyPick), [[ #ENDL
                    jmp ]], addrStr(afterAddr), [[ #ENDL
                ]]},
            })
        end

        local function makeWorldEndAsm()
            return EEex_FlattenTable({
                {[[
                    #STACK_MOD(8)
                    #MAKE_SHADOW_SPACE(96)
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)], rcx
                    mov rax, ]], addrStr(ctxPtr), [[ #ENDL
                    call qword ptr ds:[rax+0x30]
                    mov qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-16)], rax
                ]]},
                EEex_GenLuaCall('CIPDLG_AfterEndDialog', {
                    ['labelSuffix'] = '_ed',
                    ['args'] = {
                        function(off) return { 'mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-8)] #ENDL mov qword ptr ss:[rsp+#$(1)], rax #ENDL', { off } } end,
                    },
                }),
                {[[
                call_error_ed:
                    call ]], addrStr(fnApplyMailbox), [[ #ENDL
                    mov rax, qword ptr ss:[rsp+#SHADOW_SPACE_BOTTOM(-16)]
                    #DESTROY_SHADOW_SPACE
                    ret
                ]]},
            })
        end

        plans = {
            { at = siteScreenStart,   asm = makeScreenStartAsm(siteScreenStart + 5) },
            { at = siteStartHold,     asm = makeStartHoldAsm(siteStartHold + 5) },
            { at = siteHandleDisplay, asm = makeHandleDisplayAsm(siteHandleDisplay + 5) },
            { at = siteDisplayHold1,  asm = makeReplyHoldAsm(1, '_rh1', siteDisplayHold1 + 5) },
            { at = siteDisplayHold2,  asm = makeReplyHoldAsm(2, '_rh2', siteDisplayHold2 + 5) },
            { at = siteDisplayHold3,  asm = makeReplyHoldAsm(3, '_rh3', siteDisplayHold3 + 5) },
            { at = siteAsyncPick,     asm = makeAsyncPickAsm(siteAsyncPick + 5) },
            { at = siteWorldEnd,      asm = makeWorldEndAsm() },
        }

        for _, p in ipairs(plans) do
            p.original = read(p.at, 5)
            p.trampoline = EEex_JITNear(p.asm)
        end
    end)

    if not prepOk then
        EEex_Free(ctxPtr)
        error(prepErr, 0)
    end

    EEex_DisableCodeProtection()
    local patchOk, patchErr = pcall(function()
        for _, p in ipairs(plans) do
            assert(read(p.at, 5) == p.original, 'hook site changed during installation')
            EEex_JITAt(p.at, { 'jmp short ', p.trampoline, ' #ENDL' })
            local disp = signed32(EEex_Read32(p.at + 1))
            assert(EEex_Read8(p.at) % 256 == 0xE9 and p.at + 5 + disp == p.trampoline,
                'hook write verification failed')
        end
    end)
    if not patchOk then
        for _, p in ipairs(plans) do
            for i = 1, #p.original do
                local b = p.original:byte(i)
                EEex_Write8(p.at + i - 1, b >= 128 and b - 256 or b)
            end
        end
        EEex_EnableCodeProtection()
        EEex_Free(ctxPtr)
        error(patchErr, 0)
    end
    EEex_EnableCodeProtection()

    if type(EEex_GameState_AddDestroyedListener) == 'function' then
        EEex_GameState_AddDestroyedListener(resetSession)
    end

    state.ctxPtr = ctxPtr
    state.fnApplyMailbox = fnApplyMailbox
    state.installed = true
    log('active; ' .. build.name .. '; party-wide class, kit, and race dialogue checks enabled')
end

if not EEex_Active then
    log('inactive: EEex is required')
    return
end
for _, name in ipairs({
    'EEex_GameState_AddInitializedListener', 'EEex_GetImageBase', 'EEex_ReadLString',
    'EEex_Read8', 'EEex_Read16', 'EEex_Read32', 'EEex_Write8', 'EEex_BAnd',
    'EEex_Malloc', 'EEex_Free', 'EEex_Memset', 'EEex_FlattenTable', 'EEex_GenLuaCall',
    'EEex_JITNear', 'EEex_JITAt', 'EEex_DisableCodeProtection', 'EEex_EnableCodeProtection',
}) do
    if type(_G[name]) ~= 'function' then
        log('inactive: missing EEex API ' .. name)
        return
    end
end
if type(EEex_LuaCallReturnType) ~= 'table' then
    log('inactive: missing EEex API EEex_LuaCallReturnType')
    return
end

pcall(registerOptions)

EEex_GameState_AddInitializedListener(function()
    pcall(syncConfigFromOptions)
    if state.attempted then return end
    state.attempted = true
    local ok, err = pcall(install)
    if not ok then log('inactive; native behavior retained: ' .. tostring(err)) end
end)
