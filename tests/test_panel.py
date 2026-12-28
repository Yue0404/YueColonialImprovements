"""回放界面事件，统计城市枚举与定向查询次数。"""
from pathlib import Path
import unittest

try:
    from lupa.lua53 import LuaRuntime
except ImportError:
    LuaRuntime = None

MOD = Path(__file__).resolve().parents[1] / "YueColonialImprovements"

MOCK = r"""
callbacks, counts, sent = {}, {members=0, visits=0, finds=0, plots=0}, {}
print = function() end
include = function() end
Modding = {IsModActive=function() return false end}
Events = setmetatable({}, {__index=function(_,name)
    return {Add=function(fn) callbacks[name]=fn end}
end})
Game = {GetLocalPlayer=function() return 0 end, GetCurrentGameTurn=function() return 5 end}
GameConfiguration = {IsAnyMultiplayer=function() return false end}
PlayerConfigurations = {[0]={IsHuman=function() return true end},
    [1]={IsHuman=function() return false end}}
GameInfo = {Improvements=function() return function() end end,
    Improvement_ValidResources=function() return function() end end}
PlayerOperations = {EXECUTE_SCRIPT=1}
UI = {RequestPlayerOperation=function(...) sent[#sent+1]={...} end}
Yue_CITrace = function()
    local noop = function() end
    return {log=noop, city=noop, pulse=noop, plot=noop, unit=noop, menu=noop}
end
local plots = {}
local function makePlayer(owner)
    local cities = {}
    for i=1,4 do
        local index = owner*10+i
        local props = {}
        local plot = {GetIndex=function() return index end, GetOwner=function() return owner end,
            GetProperty=function(_,k) return props[k] end}
        plots[index] = plot
        cities[i] = {GetID=function() return i end, GetOwner=function() return owner end,
            GetX=function() return index end, GetY=function() return 0 end,
            GetOriginalOwner=function() return i == 1 and 2 or owner end,
            IsOccupied=function() return i == 1 end,
            GetOwnerBeforeOccupation=function() return 2 end}
    end
    local collection = {
        FindID=function(_,id) counts.finds=counts.finds+1; return cities[id] end,
        Members=function()
            counts.members=counts.members+1
            local i=0
            return function()
                i=i+1
                if cities[i] then counts.visits=counts.visits+1; return i,cities[i] end
            end
        end
    }
    return {IsMajor=function() return true end, GetCities=function() return collection end}
end
Players = {[0]=makePlayer(0), [1]=makePlayer(1)}
PlayerManager = {GetAliveMajorIDs=function() return {0,1} end}
Map = {GetPlot=function(x) counts.plots=counts.plots+1; return plots[x] end}
GetUnitActionsTable = function() return {} end
"""


@unittest.skipIf(LuaRuntime is None, "需要可选的 lupa 以执行 Lua 模拟")
class PanelTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime()
        self.lua.execute(MOCK)
        for name in ("Yue_CI_Rules.lua", "Yue_CI_UnitPanel.lua"):
            self.lua.execute((MOD / name).read_text(encoding="utf-8"))

    def check(self, expression):
        self.assertTrue(self.lua.eval(expression), expression)

    def test_load_scans_once_activation_only_checks_pending(self):
        self.lua.execute('callbacks.LoadScreenClose()')
        self.check("counts.members==2 and counts.visits==8 and #sent==2")
        self.lua.execute('callbacks.PlayerTurnActivated(1); callbacks.PlayerTurnActivated(0)')
        self.check("counts.members==2 and counts.visits==8 and counts.finds==2")
        self.lua.execute('for i=1,20 do callbacks.PlayerTurnActivated(0) end')
        self.check("counts.members==2 and counts.visits==8 and counts.finds==2")

    def test_events_target_city_and_ai_in_single_player(self):
        self.lua.execute('callbacks.CityAddedToMap(1,1); callbacks.CityOccupationChanged(0,1)')
        self.check("counts.members==0 and counts.visits==0 and counts.finds==2 and #sent==1")
        self.lua.execute('callbacks.PlayerTurnActivated(0)')
        self.check("counts.members==0 and counts.finds==4 and #sent==3")

    def test_multiplayer_rejects_ai_report(self):
        self.lua.execute('GameConfiguration.IsAnyMultiplayer=function() return true end; '
                         'callbacks.CityOccupationChanged(1,1); callbacks.LoadScreenClose()')
        self.check("counts.members==1 and counts.visits==4 and counts.finds==0 and #sent==1")

    def test_unknown_rule_row_is_rejected(self):
        self.lua.execute("""
            Players[0].IsAlive=function() return true end
            Players[0]:GetCities().GetCapitalCity=function()
                return {GetOwner=function() return 0 end}
            end
            GameInfo.Resources={[3]={ResourceType="RESOURCE_TEST"}}
            unknownPlot={GetResourceType=function() return 3 end}
        """)
        self.check('Yue_CI.check(0,unknownPlot,{ImprovementType="UNKNOWN"})==nil')

    def test_swap_replays_native_and_only_reports_valid_colonial_swap(self):
        self.lua.execute("""
            swapCalls, plotReads, purchaseReads = 0, 0, 0
            OnClickSwapTile=function(index)
                swapCalls=swapCalls+1
                return "native:"..index
            end
            selected={GetOwner=function() return selectedOwner end, GetID=function() return 7 end}
            plot={GetOwner=function() return plotOwner end, GetImprovementType=function() return 42 end}
            prior={GetOwner=function() return priorOwner end, GetID=function() return priorID end}
            UI.GetHeadSelectedCity=function() return selected end
            Map.GetPlotByIndex=function() plotReads=plotReads+1; return plot end
            Cities={GetPlotPurchaseCity=function() purchaseReads=purchaseReads+1; return prior end}
            GameInfo.Improvements={[42]={Index=42,ImprovementType="IMPROVEMENT_Yue_CI_TEST"}}
        """)
        self.lua.execute((MOD / "Yue_CI_PlotInfo.lua").read_text(encoding="utf-8"))
        self.lua.execute("""
            local function click()
                local before=swapCalls
                assert(OnClickSwapTile(12)=="native:12")
                assert(swapCalls==before+1)
            end
            selected=nil; click()
            assert(plotReads==0 and purchaseReads==0 and #sent==0)
            selectedOwner=1; selected={GetOwner=function() return selectedOwner end, GetID=function() return 7 end}
            click()
            assert(plotReads==0 and purchaseReads==0 and #sent==0)
            selectedOwner=0; plotOwner=1; click()
            assert(purchaseReads==0 and #sent==0)
            plotOwner=0; GameInfo.Improvements[42].ImprovementType="IMPROVEMENT_MINE"; click()
            assert(purchaseReads==0 and #sent==0)
            GameInfo.Improvements[42].ImprovementType="IMPROVEMENT_Yue_CI_TEST"
            priorOwner=0; priorID=7; click()
            assert(purchaseReads==1 and #sent==0)
            priorOwner=1; priorID=8; click()
            assert(purchaseReads==2 and #sent==0)
            priorOwner=0; click()
            assert(swapCalls==7 and #sent==1)
            assert(sent[1][1]==0 and sent[1][2]==PlayerOperations.EXECUTE_SCRIPT)
            local args=sent[1][3]
            assert(args.OnStart=="Yue_CI_AfterSwap" and args.Yue_CIIndex==12
                and args.Yue_CICity==7 and args.Yue_CIPrevious==8 and args.Yue_CIType==42)
        """)


if __name__ == "__main__":
    unittest.main()
