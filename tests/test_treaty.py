"""回放高卢城市占领与和平事件，验证无割让凭据时不会转正。"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_city_identity import LuaRuntime, MOCK, MOD

# 复用城市事件测试的隔离环境，玩法脚本使用真实文件。
TREATY_MOCK = r"""
local p5={IsMajor=function() return true end, IsAlive=function() return true end,
    IsFreeCities=function() return false end}
Players[5]=p5
city.id=196610
city.occupied=true
city.GetOriginalOwner=function() return 5 end
city.IsOccupied=function(self) return self.occupied end
Yue_CI.canReport=function(sender,owner) return sender==owner end
Yue_CI.snapshot=function(c)
    local raw=center:GetProperty("Yue_CI_OccupationV1")
    if not raw then return nil end
    local prior=tonumber(raw:match("^[^|]+|[^|]+|(.+)$"))
    if prior==nil then return nil end
    return prior>=0,prior
end
Yue_CI.occupation=function(c) local occupied=Yue_CI.snapshot(c); return occupied end
PlayerManager={GetAliveMajorIDs=function() return {0,2,5} end}
DealItemTypes={CITIES=1}
queries={}
DealManager={GetPlayerDeals=function(a,b)
    queries[tostring(a).."/"..tostring(b)]=(queries[tostring(a).."/"..tostring(b)] or 0)+1
    return nil
end}
-- 模拟高卢条约成交时的工作交易。历史交易查询仍返回空。
DealDirection={INCOMING=0,OUTGOING=1}
subtype=1
local item={
    GetType=function() return 1 end, GetSubType=function() return subtype end,
    GetFromPlayerID=function() return 5 end, GetToPlayerID=function() return 0 end,
    GetValueType=function() return 196610 end, GetEnactedTurn=function() return -1 end
}
local working={
    Items=function() local i=0; return function() i=i+1; if i==1 then return item end end end
}
workingEnabled=false
workingQueries=0
DealManager.GetWorkingDeal=function(direction,recipient,giver)
    workingQueries=workingQueries+1
    if workingEnabled and direction==DealDirection.INCOMING and recipient==0 and giver==5 then
        return working
    end
end
function enableWorking() workingEnabled=true end
function clearOccupation() city.occupied=false end
function occupationChanged() Events.CityOccupationChanged.fire(0,196610) end
function peace(a,b) Events.DiplomacyMakePeace.fire(a,b) end
function deal() Events.DiplomacyDealEnacted.fire(0,5) end
function sync(prior,owner)
    GameEvents.Yue_CI_SyncOccupation.fire(owner or 0, {
        Yue_CITurn=Game.GetCurrentGameTurn(), Yue_CIOwner=owner or 0, Yue_CICity=196610,
        Yue_CIPrior=prior, Yue_CIIndex=0
    })
end
"""


@unittest.skipIf(LuaRuntime is None, "需要可选的 lupa 以执行 Lua 模拟")
class TreatyTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime()
        self.lua.execute(MOCK)
        self.lua.execute(TREATY_MOCK)
        self.lua.execute((MOD / "Yue_CI_Gameplay.lua").read_text(encoding="utf-8"))
        self.lua.execute('''setup(0,4)
tile:SetProperty("Yue_CI_Origin","O2|0|7|0|4|5|42|0|4|5")
''')

    def check(self, expression):
        self.assertTrue(self.lua.eval(expression), expression)

    def unchanged(self):
        self.check('tile.imp==42 and tile:GetProperty("Yue_CI_Origin")~=nil')
        self.check("logs.CEDE_BEGIN==nil and logs.CONVERT_OK==nil")
        self.check('center:GetProperty("Yue_CI_Generation")==4')

    def test_observed_cleared_before_peace_and_deal(self):
        self.lua.execute('''city.IsOccupied=nil
            center:SetProperty("Yue_CI_OccupationV1","0|196610|5")
            clearOccupation(); occupationChanged(); peace(0,5)
            enableWorking(); deal(); sync(-1)
        ''')
        self.check('tile.imp==9 and tile:GetProperty("Yue_CI_Origin")==nil')
        self.check("logs.CEDE_BEGIN==1 and logs.OCC_SAVED==1")

    def test_loaded_o2_records_indexed_once(self):
        self.lua.execute('''
            scans=0
            Map.GetGridSize=function() scans=scans+1; return 3,1 end
            local original=Map.GetPlotByIndex
            local properties={Yue_CI_Origin="O2|0|7|0|4|5|42|0|4|5"}
            extra={imp=42,owner=0,
                GetIndex=function() return 2 end,
                GetOwner=function(self) return self.owner end,
                GetImprovementType=function(self) return self.imp end,
                IsImprovementPillaged=function() return false end,
                GetProperty=function(_,k) return properties[k] end,
                SetProperty=function(_,k,v) properties[k]=v end}
            Map.GetPlotByIndex=function(i) if i==2 then return extra end return original(i) end
            local getHost=Cities.GetPlotPurchaseCity
            Cities.GetPlotPurchaseCity=function(p) if p==extra then return city end return getHost(p) end
            occupationChanged(); peace(0,5); enableWorking(); deal(); sync(5)
            clearOccupation(); occupationChanged(); sync(-1)
            sync(-1)
        ''')
        self.check('tile.imp==9 and extra.imp==9')
        self.check('extra:GetProperty("Yue_CI_Origin")==nil')
        self.check('scans==1 and logs.INDEX_BEGIN==1 and logs.INDEX_END==1')

    def test_working_cede_waits_for_occupation_clear(self):
        self.lua.execute("occupationChanged(); peace(0,5); enableWorking(); deal(); sync(5)")
        self.unchanged()
        self.lua.execute("clearOccupation(); occupationChanged(); sync(-1)")
        self.check('tile.imp==9 and tile:GetProperty("Yue_CI_Origin")==nil')
        self.check("logs.CEDE_BEGIN==1")

    def test_working_deal_without_matching_peace(self):
        self.lua.execute("occupationChanged(); sync(5); enableWorking(); deal(); clearOccupation(); occupationChanged(); sync(-1)")
        self.unchanged()

    def test_wrong_peace_pair(self):
        self.lua.execute("occupationChanged(); peace(2,5); sync(5); enableWorking(); deal(); clearOccupation(); occupationChanged(); sync(-1)")
        self.unchanged()

    def test_returned_city_is_not_ceded(self):
        self.lua.execute("occupationChanged(); peace(0,5); sync(5); enableWorking(); subtype=0; deal(); clearOccupation(); occupationChanged(); sync(-1)")
        self.unchanged()

    def test_candidates_do_not_survive_turn_change(self):
        self.lua.execute("""occupationChanged(); peace(0,5); enableWorking(); deal()
            sync(5)
            Game.GetCurrentGameTurn=function() return 6 end
            clearOccupation(); occupationChanged(); sync(-1)
        """)
        self.unchanged()

    def test_wrong_giver_snapshot_does_not_match(self):
        self.lua.execute("""city.IsOccupied=nil
            center:SetProperty("Yue_CI_OccupationV1","0|196610|2")
            clearOccupation(); occupationChanged(); peace(0,5)
            enableWorking(); deal(); sync(-1)
        """)
        self.unchanged()

    def test_occupation_change_alone(self):
        self.lua.execute("occupationChanged(); sync(5)")
        self.check("logs.OCC_SAVED==1")
        self.unchanged()

    def test_peace_alone(self):
        self.lua.execute("enableWorking(); peace(0,5)")
        self.check("workingQueries==0 and next(queries)==nil")
        self.unchanged()

    def test_observed_event_sequence(self):
        self.lua.execute("occupationChanged(); peace(0,5); deal(); sync(5)")
        self.check("logs.OCC_SAVED==1")
        self.check('center:GetProperty("Yue_CI_OccupationV1")=="0|196610|5"')
        self.check('queries["0/5"] and queries["5/0"]')
        self.unchanged()

    def test_other_players_peace(self):
        self.lua.execute("occupationChanged(); peace(2,5); deal(); sync(5)")
        self.unchanged()

    def test_city_no_longer_owned(self):
        self.lua.execute("""
            occupationChanged(); peace(0,5)
            city.owner=5; center.owner=5; tile.owner=5
            sync(5); deal()
        """)
        self.check("logs.OCC_SKIP~=nil and logs.OCC_SAVED==nil")
        self.unchanged()

    def test_still_occupied_cannot_report_cleared(self):
        self.lua.execute("occupationChanged(); peace(0,5); deal(); sync(-1)")
        self.check("logs.OCC_SKIP~=nil and logs.OCC_SAVED==nil")
        self.unchanged()


if __name__ == "__main__":
    unittest.main()
