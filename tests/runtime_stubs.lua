-- Bounded, signed EEex memory + heap + assembly + userdata stubs for offline validation.
edits = {}
heap = {}
ud_registry = {}
ud_aux = {}
tokens = {}

Meter = {
    near = 0, jit = 0, writes = 0, disable = 0, enable = 0,
    registrations = 0, destroyedRegistrations = 0,
    mallocs = 0, frees = 0, memsets = 0, activeAllocs = 0,
    logs = {}, targets = {}, sites = {}, assembly = {}, allocs = {},
    genLuaCalls = {},
}

local function findAlloc(a, n)
    for baseAddr, entry in pairs(heap) do
        if entry.alive and a >= baseAddr and a + n <= baseAddr + entry.size then
            return entry
        end
    end
    return nil
end

local function findSection(a, n)
    if sparseSections then
        for i = 1, #sparseSections do
            local s = sparseSections[i]
            if a >= s.first and a + n <= s.last then
                return s, a - s.first + 1
            end
        end
    end
    if image and a >= base and a + n <= base + #image then
        return { bytes = image }, a - base + 1
    end
    return nil, nil
end

local function bounds(a, n)
    local sec, offset = findSection(a, n)
    if sec then
        return 'image', sec, offset
    end
    local entry = findAlloc(a, n)
    assert(entry, 'memory access outside mapped test image and live heap: ' .. tostring(a) .. ' (+' .. tostring(n) .. ')')
    return 'heap', entry, 0
end

function EEex_GetImageBase() return base end

function EEex_BAnd(a, b)
    a = math.floor(a or 0) % 0x100000000
    b = math.floor(b or 0) % 0x100000000
    local res = 0
    local bitVal = 1
    while a > 0 and b > 0 do
        if (a % 2 == 1) and (b % 2 == 1) then
            res = res + bitVal
        end
        a = math.floor(a / 2)
        b = math.floor(b / 2)
        bitVal = bitVal * 2
    end
    return res
end

function EEex_Read8(a)
    local kind, ref, off = bounds(a, 1)
    local v
    if kind == 'image' then
        v = edits[a] or ref.bytes:byte(off)
    else
        v = ref.bytes[a - ref.addr] or 0
    end
    return v >= 128 and v - 256 or v
end

function EEex_Read16(a)
    local v = EEex_Read8(a) % 256 + (EEex_Read8(a + 1) % 256) * 256
    return v >= 32768 and v - 65536 or v
end

function EEex_Read32(a)
    local v = EEex_Read16(a) % 65536 + (EEex_Read16(a + 2) % 65536) * 65536
    return v >= 0x80000000 and v - 0x100000000 or v
end

function EEex_ReadLString(a, n)
    assert(n <= 1024, 'unbounded native stack allocation')
    local kind, ref, off = bounds(a, n)
    assert(kind == 'image', 'ReadLString expected on image')
    local value = ref.bytes:sub(off, off + n - 1)
    for address, v in pairs(edits) do
        local i = address - a + 1
        if i >= 1 and i <= n then
            value = value:sub(1, i - 1) .. string.char(v) .. value:sub(i + 1)
        end
    end
    return value:match('^[^%z]*')
end

function EEex_Write8(a, v)
    assert(v >= -128 and v <= 127, 'Write8 requires a signed byte')
    local kind, ref = bounds(a, 1)
    if kind == 'image' then
        Meter.writes = Meter.writes + 1
        edits[a] = v % 256
    else
        ref.bytes[a - ref.addr] = v % 256
    end
end

function EEex_Malloc(size)
    assert(size > 0 and size <= 0x100000, 'unexpected Malloc size')
    Meter.mallocs = Meter.mallocs + 1
    if failure == 'malloc_null' then return 0 end
    if failure == 'malloc_throw' then error('injected malloc failure') end
    local addr = base + 0x5000000 + Meter.mallocs * 0x100000
    heap[addr] = { addr = addr, size = size, alive = true, bytes = {} }
    Meter.activeAllocs = Meter.activeAllocs + 1
    Meter.allocs[Meter.mallocs] = addr
    return addr
end

function EEex_Free(addr)
    local entry = heap[addr]
    assert(entry and entry.alive, 'invalid or double EEex_Free')
    entry.alive = false
    Meter.frees = Meter.frees + 1
    Meter.activeAllocs = Meter.activeAllocs - 1
end

function EEex_Memset(addr, val, size)
    assert(val >= -128 and val <= 255, 'invalid Memset value')
    local entry = findAlloc(addr, size)
    assert(entry, 'Memset outside live heap allocation')
    Meter.memsets = Meter.memsets + 1
    if failure == 'memset_throw' then error('injected memset failure') end
    local b = val % 256
    for i = 0, size - 1 do entry.bytes[addr - entry.addr + i] = b end
end

function EEex_DisableCodeProtection() Meter.disable = Meter.disable + 1 end
function EEex_EnableCodeProtection() Meter.enable = Meter.enable + 1 end

function EEex_FlattenTable(tbl)
    local out = {}
    local function rec(t)
        for i = 1, #t do
            local v = t[i]
            if type(v) == 'table' then
                -- Check if parameter substitution tuple like { 123 } vs nested assembly table
                local allScalar = (#v > 0)
                for j = 1, #v do
                    if type(v[j]) == 'table' then allScalar = false; break end
                end
                if allScalar and #out > 0 and type(out[#out]) == 'string' and out[#out]:find('#$(', 1, true) then
                    local prev = out[#out]
                    for j = 1, #v do
                        prev = prev:gsub('#%$%(' .. j .. '%)', tostring(v[j]))
                    end
                    out[#out] = prev
                else
                    rec(v)
                end
            else
                out[#out + 1] = tostring(v)
            end
        end
    end
    rec(tbl)
    return { table.concat(out, '') }
end

EEex_LuaCallReturnType = {
    Boolean = 0,
    Number = 1,
}

function EEex_GenLuaCall(funcName, meta)
    assert(type(funcName) == 'string' and #funcName > 0, 'invalid GenLuaCall funcName')
    local suffix = (meta and meta.labelSuffix) or ''
    local args = (meta and meta.args) or {}
    local parts = { '; GenLuaCall ' .. funcName .. '\n' }
    for i = 1, #args do
        local argAsm = EEex_FlattenTable(args[i](48 + (i - 1) * 8))
        parts[#parts + 1] = argAsm[1] .. '\n'
    end
    parts[#parts + 1] = 'test eax, eax\njnz call_error' .. suffix .. '\n'
    Meter.genLuaCalls[#Meter.genLuaCalls + 1] = funcName
    return { table.concat(parts, '') }
end

-- Enforce EEex_Assembly.lua's branchUsingLabel check so single-token non-digit
-- branch operands (such as `jmp rax` or `call rcx`) are caught offline.
local function checkEEexAssemblyLabels(asm)
    local normalized = asm:gsub('#ENDL', '\n')
    local labels = {}
    for line in normalized:gmatch('[^\r\n]+') do
        local clean = line:gsub(';.*$', '')
        for lbl in clean:gmatch('([%w_]+):') do
            if lbl ~= 'ds' and lbl ~= 'ss' and lbl ~= 'cs' then
                labels[lbl] = true
            end
        end
    end
    for line in normalized:gmatch('[^\r\n]+') do
        local clean = line:gsub(';.*$', '')
        local op, target = clean:match('^%s*([%a]+)%s+([^0-9%s#]%S*)%s*$')
        if op and ({
            call=1,ja=1,jae=1,jb=1,jbe=1,jc=1,je=1,jg=1,jge=1,jl=1,jle=1,jmp=1,
            jna=1,jnae=1,jnb=1,jnbe=1,jnc=1,jne=1,jng=1,jnge=1,jnl=1,jnle=1,
            jno=1,jnp=1,jns=1,jnz=1,jo=1,jp=1,jpe=1,jpo=1,js=1,jz=1,
        })[op] then
            assert(labels[target], 'EEex branch label not defined: ' .. target .. ' in:\n' .. normalized)
        end
    end
    -- Check balanced #MAKE_SHADOW_SPACE / #DESTROY_SHADOW_SPACE
    local makes = 0
    for _ in normalized:gmatch('#MAKE_SHADOW_SPACE') do makes = makes + 1 end
    local destroys = 0
    for _ in normalized:gmatch('#DESTROY_SHADOW_SPACE') do destroys = destroys + 1 end
    assert(makes == destroys, string.format('unbalanced shadow space (%d makes vs %d destroys) in:\n%s', makes, destroys, normalized))
end

function EEex_JITNear(t)
    Meter.near = Meter.near + 1
    assert(Meter.jit == 0, 'engine write before all trampolines prepared')
    local flat = EEex_FlattenTable(t)[1]
    checkEEexAssemblyLabels(flat)
    if failure == 'near_throw' and Meter.near == fail_at then error('injected near failure') end
    local at = base + 0x4000000 + Meter.near * 0x1000
    Meter.targets[Meter.near] = at
    Meter.assembly[Meter.near] = flat
    return at
end

local function write_unsigned(a, v)
    EEex_Write8(a, v >= 128 and v - 256 or v)
end

function EEex_JITAt(a, t)
    Meter.jit = Meter.jit + 1
    Meter.sites[Meter.jit] = a
    assert(Meter.disable == 1 and Meter.enable == 0, 'patch ordering')
    assert(t[1] == 'jmp short ' and t[3] == ' #ENDL', 'unexpected 5-byte call hook assembly')
    if Meter.jit == fail_at then
        if failure == 'jit_throw' then error('injected write failure') end
        if failure == 'silent' then return end
    end
    write_unsigned(a, 0xE9)
    local displacement = (t[2] - a - 5) % 0x100000000
    if failure == 'wrong_target' and Meter.jit == fail_at then displacement = displacement + 1 end
    for i = 0, 3 do write_unsigned(a + 1 + i, math.floor(displacement / 256 ^ i) % 256) end
    if failure == 'partial' and Meter.jit == fail_at then error('injected partial write') end
end

EEex_Active = true
function EEex_GameState_AddInitializedListener(f)
    Meter.registrations = Meter.registrations + 1
    Meter.listener = f
end
function EEex_GameState_AddDestroyedListener(f)
    Meter.destroyedRegistrations = Meter.destroyedRegistrations + 1
    Meter.destroyedListener = f
end

function EEex_PtrToUD(ptr, utype)
    local entry = ud_registry[ptr]
    if not entry then return nil end
    if utype and entry.__utype and entry.__utype ~= utype then
        return entry.cast and entry.cast[utype] or nil
    end
    return entry
end

function EEex_UDToPtr(ud)
    return type(ud) == 'table' and ud.__ptr or 0
end

function EEex_GetUDAux(ud)
    local k = type(ud) == 'table' and (ud.__ptr or ud) or ud
    if not ud_aux[k] then ud_aux[k] = {} end
    return ud_aux[k]
end

function EEex_Utility_IterateCPtrList(list, fn)
    if type(list) == 'table' then
        for i = 1, #list do
            if fn(list[i]) then break end
        end
    end
end

function Infinity_SetToken(k, v)
    tokens[k] = v
end

io = {
    open = function(path, mode)
        assert(path == 'chriz_iwd_party_dialog.log' and mode == 'a', 'unexpected file output')
        return {
            write = function(_, s) Meter.logs[#Meter.logs + 1] = s end,
            close = function() end,
        }
    end,
}
print = function(s) Meter.logs[#Meter.logs + 1] = s end
Infinity_DisplayString = function() error('in-game notice forbidden') end
