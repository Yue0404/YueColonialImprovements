-- 界面与游戏逻辑共用资源匹配表，使用当前局加载后的数据。
Yue_CI = { byAction = {}, byIndex = {}, allowed = {} }
local R = Yue_CI
for row in GameInfo.Improvements() do
    if string.find(row.ImprovementType, "^IMPROVEMENT_Yue_CI_") then
        R.byAction[row.Hash] = row
        R.byIndex[row.Index] = row
        R.allowed[row.ImprovementType] = {}
    end
end
for pair in GameInfo.Improvement_ValidResources() do
    local entries = R.allowed[pair.ImprovementType]
    if entries then entries[pair.ResourceType] = true end
end

local function unlocked(player, item)
    if item.PrereqTech then
        local tech = GameInfo.Technologies[item.PrereqTech]
        if not tech or not player:GetTechs():HasTech(tech.Index) then return false end
    end
    if item.PrereqCivic then
        local civic = GameInfo.Civics[item.PrereqCivic]
        if not civic or not player:GetCulture():HasCivic(civic.Index) then return false end
    end
    return true
end

-- 市中心只保留当前控制者的确认结果。换城、易主或原址重建后旧值失效。
R.occupationKey = "Yue_CI_OccupationV1"
function R.snapshot(city)
    local center = Map.GetPlot(city:GetX(),city:GetY())
    local value = center and center:GetProperty(R.occupationKey)
    if type(value) ~= "string" then return end
    local owner, cid, prior = value:match("^(%d+)|(%d+)|(%-?%d+)$")
    if tonumber(owner) ~= city:GetOwner() or tonumber(cid) ~= city:GetID() then return end
    prior = tonumber(prior)
    return prior >= 0, prior
end

-- 联机只接受本人城市。单机由本机界面代无界面的电脑玩家读取状态。
function R.canReport(sender,owner)
    if not sender or sender < 0 or not Players[sender] or not Players[sender]:IsMajor() then return false end
    if not owner or owner < 0 or not Players[owner] or not Players[owner]:IsMajor() then return false end
    if sender == owner then return true end
    local config = PlayerConfigurations and PlayerConfigurations[owner]
    return GameConfiguration and GameConfiguration.IsAnyMultiplayer
        and not GameConfiguration.IsAnyMultiplayer() and config and config.IsHuman and not config:IsHuman()
end

function R.occupation(city)
    if city.IsOccupied then return city:IsOccupied() end
    return R.snapshot(city)
end

-- 返回首都和可选的原城。调用者只在界面已经确认本次占领状态时传入凭据。
function R.check(id, plot, row, confirmed)
    if not plot or not row or not id or id < 0 then if R.trace then R.trace.menu(id,plot,row,"bad-input",confirmed) end; return end
    local player = Players[id]
    if not player or not player:IsAlive() or not player:IsMajor() then if R.trace then R.trace.menu(id,plot,row,"player",confirmed) end; return end
    local capital = player:GetCities():GetCapitalCity()
    if not capital or capital:GetOwner() ~= id then if R.trace then R.trace.menu(id,plot,row,"no-capital",confirmed) end; return end
    local res = GameInfo.Resources[plot:GetResourceType()]
    local allowed = R.allowed[row.ImprovementType]
    if not res or not allowed or not allowed[res.ResourceType] then if R.trace then R.trace.menu(id,plot,row,"resource-mismatch",confirmed) end; return end
    if res.ResourceClassType ~= "RESOURCECLASS_LUXURY" and res.ResourceClassType ~= "RESOURCECLASS_STRATEGIC" then if R.trace then R.trace.menu(id,plot,row,"resource-class",confirmed) end; return end
    if (row.Domain == "DOMAIN_SEA") ~= plot:IsWater() then if R.trace then R.trace.menu(id,plot,row,"domain",confirmed) end; return end
    if not unlocked(player, row) then if R.trace then R.trace.menu(id,plot,row,"locked",confirmed) end; return end
    local resources = player:GetResources()
    if resources and resources.IsResourceVisible then
        if not resources:IsResourceVisible(res.Hash) then if R.trace then R.trace.menu(id,plot,row,"unrevealed",confirmed) end; return end
    elseif not unlocked(player, res) then
        if R.trace then R.trace.menu(id,plot,row,"resource-locked",confirmed) end
        return
    end
    local owner = plot:GetOwner()
    if owner == -1 then if R.trace then R.trace.menu(id,plot,row,"allow-unowned",confirmed) end; return capital end
    if owner ~= id then if R.trace then R.trace.menu(id,plot,row,"foreign",confirmed) end; return end
    local city = Cities.GetPlotPurchaseCity(plot)
    if not city or city:GetOwner() ~= id or city:GetID() == capital:GetID() then if R.trace then R.trace.menu(id,plot,row,"capital-or-no-city",confirmed) end; return end
    local founder = city:GetOriginalOwner()
    if not founder or founder < 0 or founder == id then if R.trace then R.trace.menu(id,plot,row,"founder",confirmed) end; return end
    local occupied = R.occupation(city)
    if occupied == false or (occupied == nil and not confirmed) then if R.trace then R.trace.menu(id,plot,row,"not-occupied-or-unknown",confirmed) end; return end
    if R.trace then R.trace.menu(id,plot,row,"allow-occupation",confirmed) end
    return capital, city
end
