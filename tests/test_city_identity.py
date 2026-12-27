"""以隔离的 Lua 环境回放真实玩法脚本的城市事件。"""
from pathlib import Path
import unittest

try:
    from lupa.lua53 import LuaRuntime
except ImportError:
    LuaRuntime = None

MOD = Path(__file__).resolve().parents[1] / "YunaForeignResources"

MOCK = r"""
local function events()
    return setmetatable({}, {__index=function(t,k)
        local handlers={}
        local e={Add=function(f) handlers[#handlers+1]=f end,
            fire=function(...) for _,f in ipairs(handlers) do f(...) end end}
        rawset(t,k,e)
        return e
    end})
end
Events, GameEvents = events(), events()
local function noop() end
logs={}
local diag=setmetatable({log=function(name) logs[name]=(logs[name] or 0)+1 end},
    {__index=function() return noop end})
function YFRETrace() return diag end
YFRE={byIndex={[42]={ImprovementType="IMPROVEMENT_YFRE_MINE",Index=42}},
    occupationKey="YFRE_OccupationV1", occupation=function() return false end,
    snapshot=function() return nil end}
function include() end
local gameprops={}
Game={GetCurrentGameTurn=function() return 5 end,
    GetProperty=function(k) return gameprops[k] end,
    SetProperty=function(k,v) gameprops[k]=v end}
GameInfo={Improvements={IMPROVEMENT_MINE={Index=9,ImprovementType="IMPROVEMENT_MINE"}}}
UnitOperationTypes={REMOVE_IMPROVEMENT=10}
print=function() end
local function plot(index,x)
    local props={}
    return {index=index,x=x,owner=-1,imp=-1,host=nil,
        GetIndex=function(self) return self.index end,
        GetX=function(self) return self.x end, GetY=function() return 0 end,
        GetOwner=function(self) return self.owner end,
        GetProperty=function(_,k) return props[k] end,
        SetProperty=function(_,k,v) props[k]=v end,
        GetImprovementType=function(self) return self.imp end,
        IsImprovementPillaged=function() return false end}
end
center=plot(0,0)
tile=plot(1,1)
local plots={[0]=center,[1]=tile}
city={owner=0,id=7,x=0,
    GetOwner=function(self) return self.owner end,
    GetID=function(self) return self.id end,
    GetX=function(self) return self.x end, GetY=function() return 0 end,
    GetOriginalOwner=function() return 0 end}
Players={}
for id=0,2 do
    local playerID=id
    Players[id]={IsMajor=function() return true end, IsAlive=function() return true end,
        IsFreeCities=function() return false end,
        GetCities=function() return {
            FindID=function(_,n) if city.owner==playerID and city.id==n then return city end end,
            GetCapitalCity=function() return city.owner==playerID and city or nil end
        } end}
end
Map={GetPlot=function(x,y) if y==0 then return plots[x] end end,
    GetPlotByIndex=function(i) return plots[i] end,
    GetGridSize=function() return 2,1 end,
    GetCityPlots=function() return {GetPurchasedPlots=function() return {0,1} end} end,
    GetPlotXYWithRangeCheck=function(x,y,dx,dy) if dy==0 then return plots[x+dx] end end}
CityManager={GetCityAt=function(x,y) if x==0 and y==0 then return city end end}
Cities={GetPlotPurchaseCity=function(p) return p.host end}
ImprovementBuilder={SetImprovementType=function(p,k) p.imp=k end}
function setup(owner,gen)
    city.owner=owner
    center.owner=owner;center.host=city
    center:SetProperty("YFRE_Generation",gen)
    tile.owner=owner;tile.host=city;tile.imp=42
    tile:SetProperty("YFRE_Origin","O2|0|7|0|1|0|42|0|1|0")
end
function built() GameEvents.CityBuilt.fire(city.owner,city.id,0,0) end
function conquer(old) GameEvents.CityConquered.fire(city.owner,old,city.id,0,0) end
function added() Events.CityAddedToMap.fire(city.owner,city.id,0,0) end
"""


@unittest.skipIf(LuaRuntime is None, "需要可选的 lupa 以执行 Lua 模拟")
class CityIdentityTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime()
        self.lua.execute(MOCK)
        self.lua.execute((MOD / "YFRE_Gameplay.lua").read_text(encoding="utf-8"))

    def check(self, expression):
        self.assertTrue(self.lua.eval(expression), expression)

    def test_first_founding_converts(self):
        self.lua.execute("setup(0,nil); built(); added()")
        self.check('logs.FOUND_CONFIRMED==nil and logs.FOUND_WAIT==nil')
        self.check('center:GetProperty("YFRE_Generation")==1')
        self.check('tile.imp==9 and tile:GetProperty("YFRE_Origin")==nil')

    def test_foreign_conquest_does_not_refound(self):
        self.lua.execute("setup(0,4); city.owner=1; city.id=8; center.owner=1; tile.owner=1; built(); conquer(0); added()")
        self.check('logs.FOUND_SKIP_CAPTURE==1 and logs.FOUND_CONFIRMED==nil')
        self.check('center:GetProperty("YFRE_Generation")==4')
        self.check('tile.imp==42 and tile:GetProperty("YFRE_Origin")~=nil')

    def test_founder_retake_and_repeated_changes(self):
        self.lua.execute("""
            setup(0,4)
            city.owner=1;city.id=8;center.owner=1;tile.owner=1
            built();conquer(0);added()
            city.owner=0;city.id=9;center.owner=0;tile.owner=0
            built();conquer(1);added()
            city.owner=2;city.id=10;center.owner=2;tile.owner=2
            built();conquer(0);added()
        """)
        self.check('logs.FOUND_SKIP_CAPTURE==2 and logs.FOUND_WAIT==1 and logs.FOUND_CANCEL_CONQUER==1 and logs.FOUND_CONFIRMED==nil')
        self.check('center:GetProperty("YFRE_Generation")==4')
        self.check('tile.imp==42 and tile:GetProperty("YFRE_Origin")~=nil')

    def test_rebuild_same_site_without_conquest(self):
        self.lua.execute("setup(0,4); built(); added()")
        self.check('logs.FOUND_CONFIRMED==1 and logs.FOUND_CANCEL_CONQUER==nil')
        self.check('center:GetProperty("YFRE_Generation")==5')
        self.check('tile.imp==9 and tile:GetProperty("YFRE_Origin")==nil')


if __name__ == "__main__":
    unittest.main()
