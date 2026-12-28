-- 沿用当前已启用的面板入口。多个替换共存时，优先级与原加载顺序相同。
local active = Modding.IsModActive
local xp2 = active("4873eb62-8ccc-4574-b784-dda455e74e68")
local xp1 = active("1B28771A-C749-434B-9053-D1380C553DE9")
local panel = xp2 and "UnitPanel_Expansion2" or xp1 and "UnitPanel_Expansion1" or "UnitPanel"
if active("a37c6eda-1c44-4c61-b66f-c5048af62b88") then
    panel = xp2 and "UnitPanel_XP2_Wrapper" or xp1 and "UnitPanel_XP1_Wrapper" or "UnitPanel_Vanilla_Wrapper"
elseif xp2 and active("bfca793c-4b44-4eec-9d1a-6de11580e508") then
    panel = "DC_UnitPanel"
elseif active("703d73d3-9977-4603-9bed-749659a9a178") then
    panel = "BES_UnitPanel"
end
include(panel)
if not GetUnitActionsTable then
    for _, name in ipairs({"UnitPanel_Expansion2", "UnitPanel_Expansion1", "UnitPanel"}) do
        include(name)
        if GetUnitActionsTable then break end
    end
end
include("Yue_CI_Rules")
local rules = Yue_CI
include("Yue_CI_Trace")
local D = Yue_CITrace("UI")
rules.trace=D
D.log("PANEL","name",panel)
local originalActions = GetUnitActionsTable

local function guarded(callback, row, id, unitID, x, y)
    return function(...)
        local unit = UI.GetHeadSelectedUnit()
        if not unit or unit:GetOwner() ~= id or Game.GetLocalPlayer() ~= id or unit:GetID() ~= unitID
            or unit:GetX() ~= x or unit:GetY() ~= y then return end
        local plot = Map.GetPlot(x,y)
        D.unit(unit,plot)
        D.plot("BUILD_UI",plot,"action",row.ImprovementType)
        local capital, city = rules.check(id, plot, row)
        if not capital then return end
        -- 用同步指令传递本次建造单位。即使用完最后一次次数，仍有可核验的建造者。
        UI.RequestPlayerOperation(id, PlayerOperations.EXECUTE_SCRIPT, {
            OnStart = "Yue_CI_BeforeBuild", Yue_CIUnit = unitID, Yue_CIIndex = plot:GetIndex(),
            Yue_CIType = row.Index, Yue_CICity = city and city:GetID() or -1,
            Yue_CIPrior = city and city.GetOwnerBeforeOccupation and city:GetOwnerBeforeOccupation() or -1
        })
        D.log("BUILD_DISPATCH","id",id,"unit",unitID,"x",x,"y",y)
        return callback(...)
    end
end

function GetUnitActionsTable(unit)
    local actions = originalActions(unit)
    if not actions or not actions.BUILD then return actions end
    local id, x, y = unit:GetOwner(), unit:GetX(), unit:GetY()
    local plot = Map.GetPlot(x,y)
    for i = #actions.BUILD, 1, -1 do
        local action = actions.BUILD[i]
        local row = rules.byAction[action.CallbackVoid1]
        if row then
            if action.userTag ~= UnitOperationTypes.BUILD_IMPROVEMENT or not rules.check(id, plot, row) then
                table.remove(actions.BUILD, i)
            else
                action.helpString = (action.helpString or "") .. "[NEWLINE]" .. Locale.Lookup(row.Description)
                action.CallbackFunc = guarded(action.CallbackFunc, row, id, unit:GetID(), x, y)
            end
        end
    end
    return actions
end
print("[Yue_CI] 建造规则已载入 " .. panel)

-- 攻克时还未选择是否保留城市。只在占领变化后读取，读档和回合开始时补齐旧记录。
local function reportOccupation(city,changed)
    local sender,owner = Game.GetLocalPlayer(),city:GetOwner()
    if not rules.canReport(sender,owner) or not city.IsOccupied then return end
    local center = Map.GetPlot(city:GetX(),city:GetY())
    if not center or center:GetOwner() ~= owner then return end
    local occupied = city:IsOccupied()
    if occupied == nil then return end
    local prior = -1
    if occupied then
        prior = city.GetOwnerBeforeOccupation and city:GetOwnerBeforeOccupation()
        if not prior or prior < 0 or prior == owner then return end
    end
    local cached,oldPrior = rules.snapshot(city)
    D.log("OCC_READ","id",owner,"city",city:GetID(),"occ",occupied,"prior",prior,"stored",cached,"storedPrior",oldPrior,"eventDriven",changed)
    if not changed and cached == occupied and oldPrior == prior then return end
    if not changed and not occupied and cached == nil and not center:GetProperty("Yue_CI_OccupationSource") then return end
    print("[Yue_CI] 核对占领状态",changed and "事件" or "补录",owner,city:GetID(),occupied,prior)
    D.log("OCC_SEND","id",owner,"city",city:GetID(),"occ",occupied,"prior",prior,"sender",sender)
    UI.RequestPlayerOperation(sender,PlayerOperations.EXECUTE_SCRIPT,{
        OnStart="Yue_CI_SyncOccupation",Yue_CIOwner=owner,Yue_CICity=city:GetID(),
        Yue_CIIndex=center:GetIndex(),Yue_CIPrior=prior,Yue_CITurn=Game.GetCurrentGameTurn()
    })
end

-- 只在载入时核对一次存量。其后只复查近期易主或收到占领通知的城市。
local recheck = {}
local function queueCity(owner,cid,changed)
    D.log(changed and "OCC_CHANGE" or "CITY_ADDED","id",owner,"city",cid)
    D.city(changed and "occupation" or "added",owner,cid,true,true)
    if not rules.canReport(Game.GetLocalPlayer(),owner) then return end
    local city = Players[owner]:GetCities():FindID(cid)
    if not city then return end
    local center = Map.GetPlot(city:GetX(),city:GetY())
    if not center then return end
    recheck[center:GetIndex()] = {owner,cid}
    if changed then reportOccupation(city,true) end
end

Events.CityOccupationChanged.Add(function(owner,cid) queueCity(owner,cid,true) end)
Events.CityAddedToMap.Add(function(owner,cid) queueCity(owner,cid,false) end)
Events.LoadScreenClose.Add(function()
    local sender = Game.GetLocalPlayer()
    D.log("LOAD_CLOSE","localPlayer",sender)
    if not rules.canReport(sender,sender) then return end
    for _,id in ipairs(PlayerManager.GetAliveMajorIDs()) do
        if rules.canReport(sender,id) then
            for _,city in Players[id]:GetCities():Members() do
                local center = Map.GetPlot(city:GetX(),city:GetY())
                if center and (city:GetOriginalOwner() ~= id or center:GetProperty("Yue_CI_OccupationSource")
                    or center:GetProperty(rules.occupationKey)) then
                    recheck[center:GetIndex()] = {id,city:GetID()}
                    local occupied, prior = rules.snapshot(city)
                    if occupied == true then print("[Yue_CI] 载入占领记录",id,city:GetID(),occupied,prior) end
                    reportOccupation(city)
                end
            end
        end
    end
end)
Events.PlayerTurnActivated.Add(function(id)
    if id ~= Game.GetLocalPlayer() then return end
    D.log("PLAYER_BEGIN","id",id)
    D.pulse("activated",true)
    local pending = recheck
    recheck = {}
    for index,pair in pairs(pending) do
        local city = Players[pair[1]]:GetCities():FindID(pair[2])
        local center = city and Map.GetPlot(city:GetX(),city:GetY())
        if center and center:GetIndex() == index then reportOccupation(city) end
    end
end)
