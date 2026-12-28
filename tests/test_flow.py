"""通过真实脚本回放界面建造、归还和换地事件。"""
import unittest

from test_city_identity import LuaRuntime, MOCK, MOD


# 复用城市事件桩，仅补充建造、同步指令和换地所需的游戏接口。
FLOW = r"""
local row={Index=42,Hash=420,ImprovementType="IMPROVEMENT_Yue_CI_MINE",Domain="DOMAIN_LAND",Description="矿山"}
-- 游戏表同时支持枚举和按类型索引。
GameInfo.Improvements=setmetatable({
    [42]=row, IMPROVEMENT_MINE={Index=9,ImprovementType="IMPROVEMENT_MINE"}
}, {__call=function() local done=false; return function()
    if not done then done=true; return row end
end end})
GameInfo.Improvement_ValidResources=function() local done=false; return function()
    if not done then done=true; return {ImprovementType=row.ImprovementType,ResourceType="RESOURCE_IRON"} end
end end
GameInfo.Resources={[3]={Index=3,Hash=3,ResourceType="RESOURCE_IRON",ResourceClassType="RESOURCECLASS_STRATEGIC"}}
local capital=city
capital.GetOriginalOwner=function() return 0 end
center.owner=0; center.host=capital
local props={}
hostCenter={index=2,owner=0,GetIndex=function(s) return s.index end,
    GetX=function() return 2 end,GetY=function() return 0 end,GetOwner=function(s) return s.owner end,
    GetProperty=function(_,k) return props[k] end,SetProperty=function(_,k,v) props[k]=v end}
host={id=8,owner=0,occupied=true,GetID=function(s) return s.id end,
    GetOwner=function(s) return s.owner end,GetX=function() return 2 end,GetY=function() return 0 end,
    GetOriginalOwner=function() return 1 end,IsOccupied=function(s) return s.occupied end,
    GetOwnerBeforeOccupation=function(s) return s.occupied and 1 or -1 end}
local plots={[0]=center,[1]=tile,[2]=hostCenter}
Map.GetPlot=function(x,y) if y==0 then return plots[x] end end
Map.GetPlotByIndex=function(i) return plots[i] end
CityManager.GetCityAt=function(x,y) if y==0 then return x==0 and capital or x==2 and host or nil end end
for id=0,2 do
    local owner=id
    Players[id].GetCities=function() return {
        GetCapitalCity=function() if owner==0 then return capital end end,
        FindID=function(_,n) if owner==0 then
            if n==7 then return capital elseif n==8 then return host end end end
    } end
end
Game.GetLocalPlayer=function() return 0 end
local gameProperties={}
Game.GetProperty=function(_,key) return gameProperties[key] end
Game.SetProperty=function(_,key,value) gameProperties[key]=value end
GameConfiguration={IsAnyMultiplayer=function() return false end}
PlayerConfigurations={[0]={IsHuman=function() return true end,
    GetCivilizationTypeName=function() return "CIVILIZATION_TEST" end}}
Modding={IsModActive=function() return false end}
Locale={Lookup=function(s) return s end}
UnitOperationTypes.BUILD_IMPROVEMENT=20
PlayerOperations={EXECUTE_SCRIPT=1}
local unit={alive=true,GetOwner=function() return 0 end,GetID=function() return 4 end,
    GetX=function() return 1 end,GetY=function() return 0 end}
Players[0].GetUnits=function() return {FindID=function(_,id)
    if id==4 and unit.alive then return unit end end} end
Players[0].GetResources=function() return {IsResourceVisible=function() return visible end} end
visible=true
tile.resource=3
tile.GetResourceType=function(s) return s.resource end
tile.IsWater=function() return false end
tile.GetImprovementOwner=function(s) return s.imp==-1 and -1 or 0 end
sequence={}
UI={GetHeadSelectedUnit=function() return unit.alive and unit or nil end,
    GetHeadSelectedCity=function() return selected end,
    RequestPlayerOperation=function(id,op,args)
        sequence[#sequence+1]=args.OnStart
        GameEvents[args.OnStart].fire(id,args)
    end}
GetUnitActionsTable=function()
    return {BUILD={{CallbackVoid1=420,userTag=20,CallbackFunc=function()
        sequence[#sequence+1]="native"
        unit.alive=false
        tile.imp=42
        Events.ImprovementAddedToMap.fire(1,0,42,0)
        return "built"
    end}}}
end
nativeSwap=true
OnClickSwapTile=function()
    if nativeSwap then tile.host=selected end
    return nativeSwap
end
local manager={}
function manager:SetPlotOwner(x,y,owner,id)
    local p=plots[x]
    if owner==false then p.owner=-1;p.host=nil
    else p.owner=owner;p.host=id==7 and capital or host end
end
WorldBuilder={CityManager=function() return manager end}
ImprovementBuilder.SetImprovementType=function(p,k) p.imp=k end
function build() return GetUnitActionsTable(unit).BUILD[1] end
function occupied() tile.owner=0;tile.host=host end
"""


@unittest.skipIf(LuaRuntime is None, "需要可选的 lupa 以执行 Lua 模拟")
class FlowTests(unittest.TestCase):
    def make_runtime(self, restore=None):
        lua = LuaRuntime()
        lua.execute(MOCK)
        lua.execute(FLOW)
        if restore:
            # 只恢复存档标量，所有游戏对象均由新环境重新创建。
            lua.eval("""function(origin,control,waiting,owner,improvement,attached)
                tile.owner=owner; tile.imp=improvement
                tile.host=attached and city or host
                tile:SetProperty("Yue_CI_Origin",origin)
                hostCenter:SetProperty("Yue_CI_OccupationSource",control)
                Game:SetProperty("Yue_CI_UnsettledRemovals",waiting)
            end""")(*restore)
        for name in ("Rules", "UnitPanel", "Gameplay", "PlotInfo"):
            lua.execute((MOD / f"Yue_CI_{name}.lua").read_text(encoding="utf-8"))
        return lua

    def setUp(self):
        self.lua = self.make_runtime()

    def check(self, expression):
        self.assertTrue(self.lua.eval(expression), expression)

    def test_unowned_last_charge_and_removal(self):
        self.lua.execute('assert(build().CallbackFunc()=="built")')
        self.check('sequence[1]=="Yue_CI_BeforeBuild" and sequence[2]=="native"')
        self.check('tile.owner==0 and tile.host==city and tile.imp==42')
        self.check('tile:GetProperty("Yue_CI_Origin")=="O2|0|7|-1|-1|-1|42|0|0|0"')
        self.lua.execute('tile.imp=-1; Events.ImprovementRemovedFromMap.fire(1,0); Events.PlayerTurnDeactivated.fire(0)')
        self.check('tile.owner==-1 and tile.host==nil and tile:GetProperty("Yue_CI_Origin")==nil')

    def test_occupied_build_and_pillage(self):
        self.lua.execute('occupied(); assert(build().CallbackFunc()=="built")')
        self.check('tile.host==city and tile:GetProperty("Yue_CI_Origin"):match("^O2|0|7|2|")~=nil')
        self.lua.execute('Events.ImprovementChanged.fire(1,0,42,0,3,true)')
        self.check('tile.host==host and tile.owner==0 and tile.imp==-1 and tile:GetProperty("Yue_CI_Origin")==nil')

    def test_swap_accepted_or_rejected(self):
        self.lua.execute('occupied(); build().CallbackFunc(); selected=host; nativeSwap=false; assert(not OnClickSwapTile(1))')
        self.check('tile.host==city and tile.imp==42 and tile:GetProperty("Yue_CI_Origin")~=nil')
        self.lua.execute('nativeSwap=true; assert(OnClickSwapTile(1))')
        self.check('tile.host==host and tile.imp==9 and tile:GetProperty("Yue_CI_Origin")==nil')

    def test_invalid_resources_and_owner_hide_action(self):
        for change in ("tile.resource=-1", "tile.resource=999", "visible=false", "tile.owner=1"):
            with self.subTest(change=change):
                self.lua = self.make_runtime()
                self.lua.execute(change)
                self.check("build()==nil")

    def test_pending_removal_survives_reload(self):
        self.lua.execute("""
            occupied(); build().CallbackFunc()
            tile.imp=-1
            Events.ImprovementRemovedFromMap.fire(1,0)
        """)
        self.check('Game:GetProperty("Yue_CI_UnsettledRemovals")=="1" and tile.host==city')
        saved = self.lua.eval("""function()
            return tile:GetProperty("Yue_CI_Origin"),
                hostCenter:GetProperty("Yue_CI_OccupationSource"),
                Game:GetProperty("Yue_CI_UnsettledRemovals"),
                tile.owner,tile.imp,tile.host==city
        end""")()
        self.assertIsInstance(saved[0], str)
        self.assertTrue(saved[1].startswith("C2|"))
        self.lua = self.make_runtime(saved)
        self.lua.execute("Events.PlayerTurnDeactivated.fire(0)")
        self.check('tile.owner==0 and tile.host==host and tile.imp==-1')
        self.check('tile:GetProperty("Yue_CI_Origin")==nil and Game:GetProperty("Yue_CI_UnsettledRemovals")==nil')


if __name__ == "__main__":
    unittest.main()
