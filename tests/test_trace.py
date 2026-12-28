"""用隔离的 Lua 模拟验证诊断采样，不访问游戏。"""
from pathlib import Path
import unittest

try:
    from lupa.lua53 import LuaRuntime
except ImportError:
    LuaRuntime = None

TRACE = Path(__file__).resolve().parents[1] / "YueColonialImprovements" / "Yue_CI_Trace.lua"

MOCK = r"""
lines, callbacks = {}, {}
print = function(s) lines[#lines+1] = s end
Game = {GetCurrentGameTurn=function() return 4 end}
GameInfo = {Improvements={}, Resources={}}
Events = setmetatable({}, {__index=function(_,name)
    return {Add=function(fn) callbacks[name]=fn end}
end})
local c = {
    GetID=function() return 7 end, GetOwner=function() return 0 end,
    GetX=function() return 0 end, GetY=function() return 0 end,
    GetPopulation=function() return 1 end
}
local other = {GetID=function() return 8 end, GetOwner=function() return 0 end}
local foreign = {GetID=function() return 7 end, GetOwner=function() return 1 end}
local function plot(i, owner)
    return {GetIndex=function() return i end, GetX=function() return i end,
        GetY=function() return 0 end, GetOwner=function() return owner end,
        GetProperty=function() return nil end}
end
local plots = {[0]=plot(0,0), [1]=plot(1,0), [2]=plot(2,0), [3]=plot(3,1)}
local hosts = {[0]=c,[1]=c,[2]=other,[3]=foreign}
Cities = {GetPlotPurchaseCity=function(p) return hosts[p:GetIndex()] end}
Map = {
    GetPlot=function(x,y) return plots[x] end,
    GetPlotByIndex=function(i) return plots[i] end,
    GetPlotXYWithRangeCheck=function(x,y,dx,dy,r)
        if dy==0 and dx>=0 and dx<=3 then return plots[dx] end
    end
}
Players = {[0]={GetCities=function() return {
    FindID=function(_,id) if id==7 then return c end end,
    GetCapitalCity=function() return c end
} end}}
"""

@unittest.skipIf(LuaRuntime is None, "需要可选的 lupa 以执行 Lua 模拟")
class TraceTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime()
        self.lua.execute(MOCK)
        self.lua.execute(TRACE.read_text(encoding="utf-8"))

    def output(self):
        return list(self.lua.globals().lines.values())

    def test_radius_fallback_and_targeted_event(self):
        self.lua.execute('local d=Yue_CITrace("GP"); callbacks.CityTileOwnershipChanged(0,7)')
        cities = [s for s in self.output() if "event=CITY " in s]
        self.assertEqual(len(cities), 1)
        self.assertIn("scope=radius3", cities[0])
        self.assertIn("count=2", cities[0])
        land = [s for s in self.output() if "event=LAND " in s]
        self.assertTrue(any("plots=0,1" in s for s in land))

    def test_full_list_preferred(self):
        self.lua.execute('Map.GetCityPlots=function() return {GetPurchasedPlots=function() return {0,1,2} end} end; local d=Yue_CITrace("GP"); d.city("test",0,7,false,true)')
        cities = [s for s in self.output() if "event=CITY " in s]
        self.assertIn("scope=full", cities[0])
        self.assertIn("count=3", cities[0])

    def test_unavailable_is_not_zero(self):
        self.lua.execute('Map.GetPlotXYWithRangeCheck=nil; local d=Yue_CITrace("GP"); d.city("test",0,7,false,true)')
        cities = [s for s in self.output() if "event=CITY " in s]
        self.assertIn("scope=unavailable", cities[0])
        self.assertIn("count=NA", cities[0])

if __name__ == "__main__":
    unittest.main()
