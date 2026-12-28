"""以隔离的 Lua 环境回放真实玩法脚本的城市事件。"""
from pathlib import Path
import unittest

try:
    from lupa.lua53 import LuaRuntime
except ImportError:
    LuaRuntime = None

MOD = Path(__file__).resolve().parents[1] / "YueColonialImprovements"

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
function Yue_CITrace() return diag end
Yue_CI={byIndex={[42]={ImprovementType="IMPROVEMENT_Yue_CI_MINE",Index=42}},
    occupationKey="Yue_CI_OccupationV1", occupation=function() return false end,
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
    center:SetProperty("Yue_CI_Generation",gen)
    tile.owner=owner;tile.host=city;tile.imp=42
    tile:SetProperty("Yue_CI_Origin","O2|0|7|0|1|0|42|0|1|0")
end
function built() GameEvents.CityBuilt.fire(city.owner,city.id,0,0) end
function conquer(old) GameEvents.CityConquered.fire(city.owner,old,city.id,0,0) end
function added() Events.CityAddedToMap.fire(city.owner,city.id,0,0) end
"""



# 额外模拟原属城、殖民设施的宿主城与另一座城市。
RECAPTURE_MOCK = r"""
local function extraPlot(index)
    local props={}
    return {index=index,owner=1,imp=-1,
        GetIndex=function(self) return self.index end,
        GetX=function(self) return self.index end, GetY=function() return 0 end,
        GetOwner=function(self) return self.owner end,
        GetProperty=function(_,k) return props[k] end,
        SetProperty=function(_,k,v) props[k]=v end,
        GetImprovementType=function(self) return self.imp end,
        IsImprovementPillaged=function() return false end}
end
hostCenter=extraPlot(2)
altCenter=extraPlot(3)
local function extraCity(id,x,founder)
    return {id=id,owner=1,alive=true,
        GetID=function(self) return self.id end,
        GetOwner=function(self) return self.owner end,
        GetX=function() return x end, GetY=function() return 0 end,
        GetOriginalOwner=function() return founder end}
end
host=extraCity(80,2,1)
alternate=extraCity(9,3,1)
center.owner=0; center.host=city; city.owner=0
city.GetOriginalOwner=function() return 1 end
center:SetProperty("Yue_CI_Generation",4)
hostCenter.host=host; altCenter.host=alternate
hostCenter:SetProperty("Yue_CI_Generation",3)
altCenter:SetProperty("Yue_CI_Generation",1)
tile.owner=1; tile.host=host; tile.imp=42
tile:SetProperty("Yue_CI_Origin","O2|1|8|0|4|1|42|2|3|1")
local plots={[0]=center,[1]=tile,[2]=hostCenter,[3]=altCenter}
local function findCity(owner,id)
    for _,c in ipairs({city,host,alternate}) do
        if c.alive~=false and c.owner==owner and c.id==id then return c end
    end
end
for id=0,2 do
    local owner=id
    Players[id].GetCities=function() return {
        FindID=function(_,n) return findCity(owner,n) end,
        GetCapitalCity=function()
            if alternate.owner==owner and alternate.alive then return alternate end
            if host.owner==owner and host.alive then return host end
            if city.owner==owner and city.alive~=false then return city end
        end
    } end
end
Map.GetPlot=function(x,y) if y==0 then return plots[x] end end
Map.GetPlotByIndex=function(i) return plots[i] end
Map.GetGridSize=function() return 4,1 end
Map.GetCityPlots=function() return {GetPurchasedPlots=function(_,c)
    local r={}
    for i=0,3 do if plots[i].host==c then r[#r+1]=i end end
    return r
end} end
CityManager.GetCityAt=function(x,y)
    if y~=0 then return end
    if x==0 and city.alive~=false then return city end
    if x==2 and host.alive then return host end
    if x==3 and alternate.alive then return alternate end
end
assignments={}
local manager={}
function manager:SetPlotOwner(x,y,owner,id)
    local p=plots[x]
    assignments[#assignments+1]={p=x,owner=owner,id=id}
    if owner==false or owner==nil then p.owner=-1;p.host=nil
    else p.owner=owner;p.host=findCity(owner,id) end
end
WorldBuilder={CityManager=function() return manager end}
function recapture()
    city.owner=1; city.id=70; center.owner=1
    tile.owner=1; tile.host=city
    built();conquer(0);added()
end
"""

@unittest.skipIf(LuaRuntime is None, "需要可选的 lupa 以执行 Lua 模拟")
class CityIdentityTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime()
        self.lua.execute(MOCK)
        self.lua.execute((MOD / "Yue_CI_Gameplay.lua").read_text(encoding="utf-8"))

    def check(self, expression):
        self.assertTrue(self.lua.eval(expression), expression)

    def test_founding_skips_city_lookup_for_ordinary_plots(self):
        self.lua.execute("""
            setup(0,nil)
            tile.imp=9
            tile:SetProperty("Yue_CI_Origin",nil)
            lookups=0
            Cities.GetPlotPurchaseCity=function(p) lookups=lookups+1; return p.host end
            built(); added()
        """)
        self.check("lookups==0")
    def test_first_founding_converts(self):
        self.lua.execute("setup(0,nil); built(); added()")
        self.check('logs.FOUND_CONFIRMED==nil and logs.FOUND_WAIT==nil')
        self.check('center:GetProperty("Yue_CI_Generation")==1')
        self.check('tile.imp==9 and tile:GetProperty("Yue_CI_Origin")==nil')

    def test_foreign_conquest_does_not_refound(self):
        self.lua.execute("setup(0,4); city.owner=1; city.id=8; center.owner=1; tile.owner=1; built(); conquer(0); added()")
        self.check('logs.FOUND_SKIP_CAPTURE==1 and logs.FOUND_CONFIRMED==nil')
        self.check('center:GetProperty("Yue_CI_Generation")==4')
        self.check('tile.imp==42 and tile:GetProperty("Yue_CI_Origin")~=nil')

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
        self.check('center:GetProperty("Yue_CI_Generation")==4')
        self.check('tile.imp==42 and tile:GetProperty("Yue_CI_Origin")~=nil')

    def test_rebuild_same_site_without_conquest(self):
        self.lua.execute("setup(0,4); built(); added()")
        self.check('logs.FOUND_CONFIRMED==1 and logs.FOUND_CANCEL_CONQUER==nil')
        self.check('center:GetProperty("Yue_CI_Generation")==5')
        self.check('tile.imp==9 and tile:GetProperty("Yue_CI_Origin")==nil')



@unittest.skipIf(LuaRuntime is None, "需要可选的 lupa 以执行 Lua 模拟")
class RecaptureTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime()
        self.lua.execute(MOCK)
        self.lua.execute(RECAPTURE_MOCK)
        self.lua.execute((MOD / "Yue_CI_Gameplay.lua").read_text(encoding="utf-8"))

    def check(self, expression):
        self.assertTrue(self.lua.eval(expression), expression)

    def test_recapture_restores_host_before_razing(self):
        self.lua.execute("recapture()")
        self.check("tile.host==host and tile.owner==1 and tile.imp==42")
        self.check('tile:GetProperty("Yue_CI_Origin")~=nil')
        self.check('center:GetProperty("Yue_CI_Generation")==4')

    def test_razed_and_rebuilt_source_does_not_inherit(self):
        self.lua.execute("""recapture()
            city.alive=false
            center:SetProperty("Yue_CI_Generation",5)
            city.alive=true; city.id=71
            Events.ImprovementChanged.fire(1,0,42,1,0,1)
        """)
        self.check('tile.owner==-1 and tile.host==nil and tile.imp==-1')
        self.check('tile:GetProperty("Yue_CI_Origin")==nil')

    def test_foreign_host_is_not_forcibly_reassigned(self):
        self.lua.execute("""host.owner=2; hostCenter.owner=2; recapture()""")
        self.check("tile.host==city and tile.owner==1 and #assignments==0")
        self.check('tile:GetProperty("Yue_CI_Origin")~=nil')

    def test_rebuilt_host_is_not_reused(self):
        self.lua.execute('hostCenter:SetProperty("Yue_CI_Generation",4); host.id=80; recapture()')
        self.check("tile.host==city and tile.owner==1 and #assignments==0")

    def test_manual_swap_still_adopts(self):
        self.lua.execute("""tile.host=alternate
            GameEvents.Yue_CI_AfterSwap.fire(1,{Yue_CIIndex=1,Yue_CICity=9,Yue_CIPrevious=80,Yue_CIType=42})
        """)
        self.check('tile.host==alternate and tile.owner==1 and tile.imp==9')
        self.check('tile:GetProperty("Yue_CI_Origin")==nil')


if __name__ == "__main__":
    unittest.main()
