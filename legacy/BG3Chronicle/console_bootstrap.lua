-- Console variant: nothing in the load order, so the PS5 player sees the same mod list.
-- 1. Copy Chronicle.lua to %LOCALAPPDATA%\Larian Studios\Baldur's Gate 3\Script Extender\chronicle\Chronicle.lua
-- 2. ScriptExtenderSettings.json next to bg3.exe: "CreateConsole": true
-- 3. After loading the save, in the SE console window: press Enter, type  server  and Enter,
--    then paste this single line and press Enter:
local s = Ext.IO.LoadFile("chronicle/Chronicle.lua"); local f, e = load(s); if f then f() else Ext.Utils.Print("[Chronicle] load failed: " .. tostring(e)) end
-- Repeat after every save load (loading resets the Lua state). Running it twice is harmless.
-- The SE console replaces Lua's load(): pass only the string (a second argument must be an environment table).
