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

    def test_radius_reuses_plot_and_snapshot_reads(self):
        self.lua.execute("""
            local original=Map.GetPlotByIndex
            lookups=0
            Map.GetPlotByIndex=function(i) lookups=lookups+1;return original(i) end
            local p=Map.GetPlot(0,0)
            pillagedReads,builderReads=0,0
            p.IsImprovementPillaged=function() pillagedReads=pillagedReads+1;return false end
            p.GetImprovementOwner=function() builderReads=builderReads+1;return 0 end
            local d=Yue_CITrace("GP")
            d.city("radius",0,7,false,true)
            radiusLookups=lookups
            d.plot("CHECK",p)
        """)
        self.assertEqual(self.lua.globals().radiusLookups, 0)
        self.assertEqual(self.lua.globals().pillagedReads, 1)
        self.assertEqual(self.lua.globals().builderReads, 1)

    def test_expiry_and_non_publish_after_last_sample(self):
        self.lua.execute("""
            currentTurn=4
            Game.GetCurrentGameTurn=function() return currentTurn end
            d=Yue_CITrace("UI")
            d.city("watch",0,7,true,true)
            for i=1,128 do d.pulse("publish",false) end
            currentTurn=6
            d.pulse("local-turn",true)
            currentTurn=7
            d.pulse("local-turn",true)
            linesAfterExpiry=#lines
            d.pulse("publish",false)
            d.pulse("local-turn",true)
        """)
        cities = [s for s in self.output() if "event=CITY " in s]
        self.assertTrue(any("via=local-turn" in s and "t=6 " in s for s in cities))
        self.assertEqual(len(self.output()), self.lua.globals().linesAfterExpiry)

    def test_publish_stops_scanning_after_last_sample(self):
        self.lua.execute("""
            local d=Yue_CITrace("UI")
            d.city("watch",0,7,true,true)
            local original=pairs
            scans=0
            pairs=function(t)
                local k,v=next(t)
                if type(v)=="table" and v.frames~=nil then
                    local iter,state,start=original(t)
                    return function(st,last)
                        local key,val=iter(st,last)
                        if key~=nil then scans=scans+1 end
                        return key,val
                    end,state,start
                end
                return original(t)
            end
            for i=1,128 do d.pulse("publish",false) end
            scans=0
            for i=1,100 do d.pulse("publish",false) end
        """)
        # 原实现每次发布仍遍历一个观察城市，100 次对应 100 次访问。
        self.assertEqual(self.lua.globals().scans, 0)

    def test_late_publish_and_restart(self):
        self.lua.execute("""
            pop=1
            local city=Players[0]:GetCities():FindID(7)
            city.GetPopulation=function() return pop end
            d=Yue_CITrace("UI")
            d.city("watch",0,7,true,true)
            for i=1,127 do d.pulse("publish",false) end
            pop=2
            d.pulse("publish",false)
            pop=3
            d.city("watch-again",0,7,true,true)
            pop=4
            d.pulse("publish",false)
        """)
        cities = [s for s in self.output() if "event=CITY " in s]
        self.assertTrue(any("via=publish128" in s and "pop=2" in s for s in cities))
        self.assertTrue(any("via=publish1" in s and "pop=4" in s for s in cities))


if __name__ == "__main__":
    unittest.main()
