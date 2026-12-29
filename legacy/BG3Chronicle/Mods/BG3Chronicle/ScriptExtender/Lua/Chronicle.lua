-- BG3 Chronicle: server-side event logger for the campaign journal.
-- Writes one JSON object per line to
--   %LOCALAPPDATA%\Larian Studios\Baldur's Gate 3\Script Extender\chronicle\<session>\part-NNNN.jsonl
-- Runs only in the server Lua state (host). Clients need nothing.
-- Can be loaded two ways:
--   1. as a normal SE mod (BootstrapServer.lua requires this file)
--   2. injected from the SE console with no mod in the load order (see console_bootstrap.lua)
-- Osiris signatures: `bg3c logger check-signatures <save>` checks them against the story in a save
-- (all found in game 4.1.1.6995620 to 4.1.1.7854485). Run it after every game patch.

local C = rawget(_G, "BG3Chronicle") or {}
_G.BG3Chronicle = C
if C.loaded then
    Ext.Utils.Print("[Chronicle] already running, session " .. tostring(C.session))
    return C
end
C.loaded = true
C.version = "0.4.0"
C.buffer = {}
C.part = 0
C.lines = 0
C.flushEvery = 25          -- events
C.flushSeconds = 20        -- or seconds, whichever first
C.lastFlush = 0
C.clockEvery = 300         -- seconds between game_clock lines
C.lastClock = 0
C.engine = nil             -- engine time of the last tick, seconds (Ext.Events.Tick)
C.ticks = nil
C.state = nil              -- last server game state seen
C.names = {}

-- ---------- helpers ----------
local function try(f, ...)
    local ok, r = pcall(f, ...)
    if ok then return r end
    return nil
end

local function epoch()
    return try(function() return Ext.Timer.ClockEpoch() end)
end

local function clock()
    return try(function() return Ext.Timer.ClockTime() end)
end

local function mono()
    return try(function() return Ext.Utils.MonotonicTime() end) or 0
end

local function guid(s)
    if type(s) ~= "string" then return s end
    local g = s:match("(%x%x%x%x%x%x%x%x%-%x%x%x%x%-%x%x%x%x%-%x%x%x%x%-%x%x%x%x%x%x%x%x%x%x%x%x)$")
    return g or s
end

-- display name, cached per GUID
local function name(s)
    if not s or s == "" or s == "NULL_00000000-0000-0000-0000-000000000000" then return nil end
    local g = guid(s)
    if C.names[g] ~= nil then return C.names[g] or nil end
    local n = try(function()
        local h = Osi.GetDisplayName(g)
        return h and Ext.Loca.GetTranslatedString(h)
    end)
    if not n or n == "" then
        n = try(function()
            local e = Ext.Entity.Get(g)
            return e and e.DisplayName and e.DisplayName.Name and e.DisplayName.Name:Get()
        end)
    end
    C.names[g] = n or false
    return n
end

local function isParty(s)
    return try(function() return Osi.IsPartyMember(guid(s), 1) == 1 end) or false
end

local NULL = "00000000-0000-0000-0000-000000000000"

local function isChar(s)
    return try(function() return Osi.IsCharacter(guid(s)) == 1 end)
end

local function who(s)
    if not s then return nil end
    local g = guid(s)
    if g == NULL or g == "" then return nil end
    return { id = g, name = name(g), party = isParty(g) or nil }
end

local function hp(s)
    return try(function()
        local e = Ext.Entity.Get(guid(s))
        return e and e.Health and { e.Health.Hp, e.Health.MaxHp }
    end)
end

local function save()
    local dir = "chronicle/" .. C.session .. "/"
    local name_ = string.format("%spart-%04d.jsonl", dir, C.part)
    local ok = try(function()
        Ext.IO.SaveFile(name_, table.concat(C.buffer, "\n") .. "\n")
        return true
    end)
    if ok then
        C.part = C.part + 1
        C.buffer = {}
    end
    C.lastFlush = mono()
end

function C.flush()
    if #C.buffer > 0 then save() end
end

function C.log(kind, data)
    data = data or {}
    data.k = kind
    data.t = epoch()
    data.clock = clock()
    data.ms = mono()
    data.n = C.lines
    C.lines = C.lines + 1
    local ok, s = pcall(Ext.Json.Stringify, data, { Beautify = false, StringifyInternalTypes = true, IterateUserdata = true, AvoidRecursion = true, MaxDepth = 4 })
    if not ok then s = Ext.Json.Stringify({ k = "error", what = kind, err = tostring(s) }, { Beautify = false }) end
    C.buffer[#C.buffer + 1] = s
    if #C.buffer >= C.flushEvery or (mono() - C.lastFlush) > C.flushSeconds * 1000 then
        save()
    end
end

-- register an Osiris listener, ignoring arities that don't exist in this build
local function on(event, arity, fn)
    local ok, err = pcall(Ext.Osiris.RegisterListener, event, arity, "after", function(...)
        local ok2, err2 = pcall(fn, ...)
        if not ok2 then C.log("error", { event = event, err = tostring(err2) }) end
    end)
    if not ok then Ext.Utils.Print("[Chronicle] cannot listen to " .. event .. "/" .. arity .. ": " .. tostring(err)) end
end

-- ---------- session ----------
C.session = (function()
    local c = clock()
    if c then return (c:gsub("[^%d]", "")):sub(1, 14) end
    return tostring(math.floor(mono()))
end)()

-- ---------- combat ----------
on("CombatStarted", 1, function(combat) C.log("combat_start", { combat = combat }) end)
on("CombatEnded", 1, function(combat) C.log("combat_end", { combat = combat }); C.flush() end)
on("CombatRoundStarted", 2, function(combat, round) C.log("round", { combat = combat, round = round }) end)
on("EnteredCombat", 2, function(obj, combat) C.log("enter_combat", { who = who(obj), combat = combat }) end)
on("TurnStarted", 1, function(obj) C.log("turn", { who = who(obj), hp = hp(obj) }) end)
on("TurnEnded", 1, function(obj) C.log("turn_end", { who = who(obj), hp = hp(obj) }) end)

on("AttackedBy", 7, function(def, owner, att, dtype, amount, cause, action)
    if isChar(def) == false then return end  -- thrown items, barrels, doors
    if amount == 0 and dtype == "" and cause == "Attack" then
        C.log("miss", { target = who(def), by = who(owner), action = action })
        return
    end
    if amount == 0 and cause ~= "Attack" then return end  -- passive riders (e.g. Pommel Strike status)
    C.log("hit", { target = who(def), by = who(owner), via = (guid(att) ~= guid(owner)) and who(att) or nil,
                   dmg = amount, type = dtype, cause = cause, action = action, hp = hp(def) })
end)
-- the party's hit points at every change: how much each healing gave back
C.lastHp = {}
on("HitpointsChanged", 2, function(obj, percent)
    local g = guid(obj)
    if C.lastHp[g] == percent or not isParty(g) then return end
    C.lastHp[g] = percent
    C.log("hp", { who = who(g), hp = hp(g), percent = percent })
end)
on("KilledBy", 4, function(def, owner, att, action)
    C.log("kill", { target = who(def), by = who(owner), via = (guid(att) ~= guid(owner)) and who(att) or nil, action = action })
end)
on("Dying", 1, function(ch) if isParty(ch) then C.log("dying", { who = who(ch) }) end end)
on("Died", 1, function(ch) C.log("died", { who = who(ch) }) end)
on("Resurrected", 1, function(ch) C.log("resurrected", { who = who(ch), hp = hp(ch) }) end)

on("UsingSpellOnTarget", 6, function(caster, target, spell, stype, elem, action)
    C.log("spell", { by = who(caster), target = who(target), spell = spell, type = stype, element = elem, action = action })
end)
on("UsingSpellAtPosition", 8, function(caster, x, y, z, spell, stype, elem, action)
    C.log("spell", { by = who(caster), pos = { x, y, z }, spell = spell, type = stype, element = elem, action = action })
end)
on("CastedSpell", 5, function(caster, spell, stype, elem, action)
    C.log("cast", { by = who(caster), spell = spell, type = stype, element = elem, action = action })
end)
on("ReactionInterruptUsed", 3, function(obj, interrupt, action)
    C.log("reaction", { who = who(obj), what = interrupt, action = action })
end)

-- statuses worth knowing (skip the noise)
local STATUS = { DOWNED = true, KNOCKED_OUT = true, FRIGHTENED = true, CHARMED = true, PRONE = true, HASTE = true,
                 RAGE = true, INVISIBLE = true, BANISHED = true, PARALYZED = true, STUNNED = true, SLEEPING = true,
                 DOMINATED = true, POLYMORPHED = true, BURNING = true, POISONED = true, BLINDED = true, HOLD_PERSON = true,
                 REVIVIFY = true, SG_Dominated = true, SG_Charmed = true, SG_Frightened = true, SG_Incapacitated = true,
                 SG_Prone = true, SG_Stunned = true, SG_Paralyzed = true, SG_Possessed = true }
on("StatusApplied", 4, function(obj, status, causee, action)
    if STATUS[status] or status:find("^SG_") then
        C.log("status", { who = who(obj), status = status, by = who(causee), action = action })
    end
end)

-- ---------- rolls, dialog, approval ----------
on("RollResult", 6, function(evt, roller, subject, result, _, criticality)
    C.log("roll", { event = evt, who = who(roller), subject = guid(subject), result = result, criticality = criticality })
end)
on("DialogStarted", 2, function(dialog, inst) C.log("dialog_start", { dialog = dialog, instance = inst }) end)
on("DialogEnded", 2, function(dialog, inst) C.log("dialog_end", { dialog = dialog, instance = inst }) end)
on("ApprovalRatingChanged", 3, function(owner, toward, value)
    C.log("approval", { companion = who(owner), toward = who(toward), value = value })
end)

-- ---------- party, progress, loot ----------
on("LeveledUp", 1, function(ch) C.log("level_up", { who = who(ch) }) end)
on("LongRestFinished", 0, function() C.log("long_rest", {}); C.flush() end)
on("ShortRested", 1, function(ch) C.log("short_rest", { who = who(ch) }) end)
on("CharacterJoinedParty", 1, function(ch) C.log("joined_party", { who = who(ch) }) end)
on("CharacterLeftParty", 1, function(ch) C.log("left_party", { who = who(ch) }) end)
on("GoldChanged", 2, function(inv, delta) C.log("gold", { who = who(inv), delta = delta }) end)
on("TemplateAddedTo", 4, function(tmpl, item, inv, addType)
    if isParty(inv) then
        C.log("item", { who = who(inv), template = guid(tmpl), item = name(item), how = addType })
    end
end)
C.lastQuest = {}
on("QuestUpdateUnlocked", 3, function(ch, quest, step)
    local key = quest .. "/" .. step
    if C.lastQuest[key] and mono() - C.lastQuest[key] < 5000 then return end  -- fires once per player
    C.lastQuest[key] = mono()
    C.log("quest", { who = who(ch), quest = quest, step = step })
end)
on("LevelGameplayStarted", 2, function(level, editor) C.log("level", { level = level }) end)
on("CrimeIsRegistered", 8, function(victim, crime, id, evidence, c1, c2, c3, c4)
    local cr = {}
    for _, c in ipairs({ c1, c2, c3, c4 }) do local w = who(c); if w then cr[#cr + 1] = w end end
    C.log("crime", { victim = who(victim), crime = crime, criminals = cr })
end)

-- ---------- game state, clock, exit ----------
-- The save's game time (Journal CurrentGameTime) is not reachable from Lua: neither the Script
-- Extender nor Osiris exposes it (checked 2026-12-14). The engine clock of Ext.Events.Tick is
-- logged instead, at every change of state and every C.clockEvery seconds, so the app can line it
-- up with the game time of the saves.
local function engine()
    return C.engine and math.floor(C.engine * 1000 + 0.5) / 1000 or nil
end

-- every change of state writes its block at once: "Running -> Save" is a save (ADR-014)
pcall(function()
    Ext.Events.GameStateChanged:Subscribe(function(e)
        C.state = tostring(e.ToState)
        C.log("game_state", { from = tostring(e.FromState), to = C.state, engine = engine(), ticks = C.ticks })
        C.flush()
    end)
end)

pcall(function()
    Ext.Events.Tick:Subscribe(function(e)
        local ok = pcall(function()
            C.engine = e.Time.Time
            C.ticks = e.Time.Ticks
        end)
        if not ok then return end
        local now = mono()
        if now - C.lastClock >= C.clockEvery * 1000 then
            C.lastClock = now
            C.log("game_clock", { engine = engine(), ticks = C.ticks, state = C.state })
        elseif #C.buffer > 0 and now - C.lastFlush > C.flushSeconds * 1000 then
            save()  -- quiet stretches: the last lines reach the disk within C.flushSeconds
        end
    end)
end)

-- the Lua state ends: the game quits, goes back to the menu or loads a save (which starts a new
-- sitting). Written at once, since nothing runs after it.
pcall(function()
    Ext.Events.Shutdown:Subscribe(function()
        C.log("shutdown", { state = C.state, engine = engine(), ticks = C.ticks })
        C.flush()
    end)
end)

C.log("session_start", { version = C.version, session = C.session,
                         game = try(function() return Ext.Utils.GameVersion() end),
                         se = try(function() return Ext.Utils.Version() end) })
C.flush()
Ext.Utils.Print("[Chronicle] v" .. C.version .. " logging to Script Extender/chronicle/" .. C.session)
return C
