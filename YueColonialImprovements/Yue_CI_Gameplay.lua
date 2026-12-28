include("Yue_CI_Rules")
local rules = Yue_CI
include("Yue_CI_Trace")
local D = Yue_CITrace("GP")
rules.trace=D
local originKey, generationKey = "Yue_CI_Origin", "Yue_CI_Generation"
local pending, busy = {}, {}

-- 每个地块独立防重入。改归属或移除设施时引擎可能再次派发事件。
local function locked(plot, fn)
    local index = plot:GetIndex()
    if busy[index] then D.log("REENTRY","p",index) end
    if busy[index] then return end
    busy[index] = true
    local ok, err = pcall(fn)
    busy[index] = nil
    if not ok then D.log("HANDLER_ERROR","p",index,"error",err) end
    if not ok then print("[Yue_CI] 地块 " .. tostring(index) .. " 处理失败 " .. tostring(err)) end
end


local function beforeBuild(id, args)
    if not args or not id or id < 0 or not Players[id] then D.log("BUILD_SKIP","reason","bad-input","p",args and args.Yue_CIIndex); return end
    local row = rules.byIndex[args.Yue_CIType]
    if not row or not args.Yue_CIUnit or not args.Yue_CIIndex then D.log("BUILD_SKIP","reason","type-or-unit","p",args and args.Yue_CIIndex); return end
    local unit = Players[id]:GetUnits():FindID(args.Yue_CIUnit)
    if not unit or unit:GetOwner() ~= id then D.log("BUILD_SKIP","reason","unit-gone","p",args and args.Yue_CIIndex); return end
    local plot = Map.GetPlot(unit:GetX(),unit:GetY())
    if not plot or plot:GetIndex() ~= args.Yue_CIIndex then D.log("BUILD_SKIP","reason","location","p",args and args.Yue_CIIndex); return end
    local capital, city = rules.check(id,plot,row,true)
    if not capital or (city and city:GetID() or -1) ~= args.Yue_CICity then D.log("BUILD_SKIP","reason","rule-or-city","p",args and args.Yue_CIIndex); return end
    D.plot("BUILD_ACCEPT",plot,"unit",args.Yue_CIUnit,"prior",args.Yue_CIPrior)
    pending[plot:GetIndex()] = { id=id, kind=row.Index, city=args.Yue_CICity, prior=args.Yue_CIPrior, turn=Game.GetCurrentGameTurn() }
end

local function sameCity(plot, city)
    if not city then return plot:GetOwner() == -1 end
    if plot:GetOwner() ~= city:GetOwner() then return false end
    local current = Cities.GetPlotPurchaseCity(plot)
    return current and current:GetOwner() == city:GetOwner() and current:GetID() == city:GetID()
end

local function assign(plot, city)
    local manager = WorldBuilder.CityManager()
    local x, y = plot:GetX(), plot:GetY()
    D.target(plot,city)
    if city then
        manager:SetPlotOwner(x,y,city:GetOwner(),city:GetID())
        D.plot("ASSIGN_DIRECT",plot)
        -- 有些规则集在玩家相同时会忽略换城。仅在原玩家仍控制此格时重试一次。
        if plot:GetOwner() == city:GetOwner() and not sameCity(plot,city) then
            manager:SetPlotOwner(x,y,false)
            D.plot("ASSIGN_CLEARED",plot)
            manager:SetPlotOwner(x,y,city:GetOwner(),city:GetID())
        end
    else
        manager:SetPlotOwner(x,y,false)
    end
    D.plot("ASSIGN_END",plot)
    return sameCity(plot,city)
end

local controlKey = "Yue_CI_OccupationSource"
local removalKey = "Yue_CI_UnsettledRemovals"
-- 旧存档中的字符串表键可能只剩数字。首次遇到旧表时让引擎识别字段名，再重新读取。
-- 新记录用带版本号的定长字段串，地块编号列表按升序保存。
local registered = false
local function readLegacy(object,key)
    if not registered then
        local fields = {owner=0,capital=0,source=0,generation=0,founder=0,kind=0,host=0,
            hostGeneration=0,hostFounder=0,city=0,prior=0,turn=0,fromFree=0,eligible=0}
        Game:SetProperty("Yue_CI_LegacyFields",fields)
        Game:SetProperty("Yue_CI_LegacyFields",nil)
        registered = true
    end
    return object:GetProperty(key)
end

local function encodeSet(values)
    local list = {}
    for key in pairs(values or {}) do list[#list+1] = tonumber(key) end
    table.sort(list)
    return table.concat(list,",")
end

local function decodeSet(value)
    local result = {}
    if type(value) == "string" then
        for token in value:gmatch("%d+") do result[token] = true end
    elseif type(value) == "table" then
        -- 旧版以地块编号的字符串为键。只接收可以确定为地块编号的条目。
        for key,v in pairs(value) do
            if v and type(key) == "string" and key:match("^%d+$") then result[key] = true end
        end
    end
    return result
end

local function saveOrigin(plot,d)
    plot:SetProperty(originKey,table.concat({"O2",d.owner,d.capital,d.source,d.generation or -1,
        d.founder or -1,d.kind,d.host or -1,d.hostGeneration or -1,d.hostFounder or -1},"|"))
    D.plot("ORIGIN_WRITE",plot,"source",d.source,"capital",d.capital,"hostAtBuild",d.host,"generation",d.generation)
end

local function origin(plot)
    local raw = plot:GetProperty(originKey)
    if not raw then return end
    if type(raw) == "table" then
        local d = readLegacy(plot,originKey)
        if not d or not d.source or not d.owner or not d.capital or not d.kind
            or (d.source ~= -1 and (not d.generation or not d.founder))
            or (d.host and (not d.hostGeneration or not d.hostFounder)) then
            D.plot("LEGACY_INVALID",plot)
            print("[Yue_CI] 无法识别旧地块记录",plot:GetIndex())
            return
        end
        saveOrigin(plot,d)
        print("[Yue_CI] 旧记录已迁移",plot:GetIndex(),d.source,d.host,d.kind)
        return d
    end
    if type(raw) ~= "string" then return end
    local owner,capital,source,generation,founder,kind,host,hgen,hfounder =
        raw:match("^O2|(%d+)|(%d+)|(%-?%d+)|(%-?%d+)|(%-?%d+)|(%d+)|(%-?%d+)|(%-?%d+)|(%-?%d+)$")
    if not owner then return end
    return {owner=tonumber(owner),capital=tonumber(capital),source=tonumber(source),
        generation=tonumber(generation),founder=tonumber(founder),kind=tonumber(kind),
        host=host ~= "-1" and tonumber(host) or nil,hostGeneration=tonumber(hgen),hostFounder=tonumber(hfounder)}
end

local function saveControl(center,d)
    center:SetProperty(controlKey,table.concat({"C2",d.owner,d.city,d.prior,d.fromFree and 1 or 0,
        d.turn or -1,encodeSet(d.eligible)},"|"))
    D.log("CONTROL_WRITE","id",d.owner,"city",d.city,"prior",d.prior,"free",d.fromFree,"since",d.turn)
end

local function getControl(center)
    local raw = center:GetProperty(controlKey)
    if type(raw) == "table" then
        local d = readLegacy(center,controlKey)
        if not d or not d.owner or not d.city or not d.prior then return end
        if d.eligible then d.eligible = decodeSet(d.eligible) end
        saveControl(center,d)
        return d
    end
    if type(raw) ~= "string" then return end
    local owner,city,prior,free,turn,list = raw:match("^C2|(%d+)|(%d+)|(%d+)|([01])|(%-?%d+)|([%d,]*)$")
    if not owner then return end
    return {owner=tonumber(owner),city=tonumber(city),prior=tonumber(prior),fromFree=free=="1",
        turn=tonumber(turn),eligible=turn ~= "-1" and decodeSet(list) or nil}
end

local removals = decodeSet(Game:GetProperty(removalKey))

local function centerOf(city)
    return Map.GetPlot(city:GetX(),city:GetY())
end

-- 城市易主时编号可能改变。市中心位置与建城代数共同标记同一座城。
local function rememberHost(data, capital)
    local center = centerOf(capital)
    data.host = center:GetIndex()
    data.hostGeneration = center:GetProperty(generationKey) or 0
    data.hostFounder = capital:GetOriginalOwner()
end

local function stillAttached(plot,data)
    local current = Cities.GetPlotPurchaseCity(plot)
    if not current or current:GetOwner() ~= plot:GetOwner() then return false end
    if not data.host then
        return current:GetOwner() == data.owner and current:GetID() == data.capital
    end
    local center = centerOf(current)
    return center:GetIndex() == data.host
        and (center:GetProperty(generationKey) or 0) == data.hostGeneration
        and current:GetOriginalOwner() == data.hostFounder
end

local function isFree(id)
    local player = Players[id]
    if player and player.IsFreeCities and player:IsFreeCities() then return true end
    local config = PlayerConfigurations and PlayerConfigurations[id]
    return config and config:GetCivilizationTypeName() == "CIVILIZATION_FREE_CITIES" or false
end

local function isMajor(id)
    return id and id >= 0 and Players[id] and Players[id]:IsMajor() and not isFree(id)
end

local function record(id, capital, city, intent)
    local data = { owner=id, capital=capital:GetID(), source=-1 }
    rememberHost(data, capital)
    if city then
        local center = centerOf(city)
        data.source = center:GetIndex()
        data.generation = center:GetProperty(generationKey) or 0
        data.founder = city:GetOriginalOwner()
        local prior = city.GetOwnerBeforeOccupation and city:GetOwnerBeforeOccupation()
        if not prior or prior < 0 then prior = intent and intent.prior end
        if not prior or prior < 0 then
            local active,previous = rules.snapshot(city)
            if active then prior = previous end
        end
        if prior and prior >= 0 and prior ~= id and not isFree(prior) then
            saveControl(center,{owner=id,city=city:GetID(),prior=prior})
        end
    end
    return data
end

local function sourceCity(data)
    if data.source == -1 then return nil end
    local center = Map.GetPlotByIndex(data.source)
    if not center or (center:GetProperty(generationKey) or 0) ~= data.generation then return nil end
    local city = CityManager.GetCityAt(center:GetX(),center:GetY())
    if city and city:GetOriginalOwner() == data.founder and city:GetOwner() == center:GetOwner() then
        return city
    end
end

-- 地块上的原属记录随存档保存，内存索引只用于快速定位同一座城市的地块。
local origins
local function trackOrigin(plot, data, add)
    if not origins or not data or data.source == -1 then return end
    local group = origins[data.source]
    if add then
        if not group then group = {}; origins[data.source] = group end
        group[plot:GetIndex()] = true
    elseif group then
        group[plot:GetIndex()] = nil
        if not next(group) then origins[data.source] = nil end
    end
end

local function onBuilt(x,y,kind,eventID)
    local row = rules.byIndex[kind]
    if not row then return end
    local plot = Map.GetPlot(x,y)
    D.plot("BUILD_EVENT",plot,"actor",eventID,"impEvent",kind)
    if not plot or plot:GetImprovementType() ~= kind or plot:GetProperty(originKey) then return end
    locked(plot, function()
        local index = plot:GetIndex()
        local intent = pending[index]
        pending[index] = nil
        if intent and (intent.kind ~= kind or intent.turn ~= Game.GetCurrentGameTurn()) then intent = nil end
        local actual = plot:GetImprovementOwner()
        local id = eventID
        if not id or id < 0 then id = actual end
        if not id or id < 0 then id = intent and intent.id end
        -- 不从同格驻军、护卫或掠夺者推断建造者。互相矛盾的所有权不得触发划地。
        local conflict = (actual and actual >= 0 and actual ~= id) or (intent and intent.id ~= id)
        local city = plot:GetOwner() >= 0 and Cities.GetPlotPurchaseCity(plot)
        local confirmed = intent and city and intent.city == city:GetID() and intent.id == id
        local capital, source = rules.check(id,plot,row,confirmed)
        D.plot("BUILD_CHECK",plot,"eventOwner",eventID,"actual",actual,"id",id,"intent",intent and intent.id,"conflict",conflict,"confirmed",confirmed,"valid",capital~=nil)
        if conflict or not capital then
            ImprovementBuilder.SetImprovementType(plot,-1)
            return
        end
        local data = record(id,capital,source,confirmed and intent or nil)
        D.log("BUILD_TARGET","p",index,"source",data.source,"hostAtBuild",data.host,"capital",data.capital)
        if not assign(plot,capital) then
            D.plot("ASSIGN_FAILED",plot,"phase","build")
            print("[Yue_CI] 无法划入首都，撤销建造 " .. tostring(index))
            if plot:GetOwner() == -1 or plot:GetOwner() == id then assign(plot,source) end
            if plot:GetImprovementType() == kind then ImprovementBuilder.SetImprovementType(plot,-1) end
            return
        end
        if plot:GetImprovementType() == -1 then ImprovementBuilder.SetImprovementType(plot,kind,id) end
        if plot:GetImprovementType() ~= kind then
            assign(plot,source)
            return
        end
        data.kind = kind
        saveOrigin(plot,data)
        trackOrigin(plot,data,true)
    end)
end

local function setWaiting(index, value)
    local key = tostring(index)
    if removals[key] == value then return end
    D.log("REMOVE_QUEUE","p",index,"waiting",value)
    removals[key] = value
    Game:SetProperty(removalKey, next(removals) and encodeSet(removals) or nil)
end

local function forget(plot,data)
    D.plot("ORIGIN_CLEAR",plot,"source",data.source,"hostAtBuild",data.host)
    plot:SetProperty(originKey,nil)
    trackOrigin(plot,data,false)
    setWaiting(plot:GetIndex(),nil)
end

local function settle(plot)
    local data = origin(plot)
    if not data then return end
    D.plot("SETTLE_CENTER",plot,"source",data.source)
    locked(plot,function()
        -- 建城由引擎分配市中心，绝不在市中心执行清空领土的操作。
        forget(plot,data)
        if plot:GetImprovementType() == data.kind then
            ImprovementBuilder.SetImprovementType(plot,-1)
        end
    end)
    D.plot("SETTLE_DONE",plot)
end

-- 接收城市必须已经由游戏确认。这里仅替换设施，绝不再次分配地块。
local function adopt(plot,city,reason)
    if not plot or not sameCity(plot,city) or plot:IsImprovementPillaged() then return end
    local kind = plot:GetImprovementType()
    local row = rules.byIndex[kind]
    if not row then return end
    D.plot("ADOPT_BEGIN",plot,"via",reason)
    local data = origin(plot)
    if not data or data.kind ~= kind then D.plot("CONVERT_SKIP",plot,"reason","record"); return end
    local regular = GameInfo.Improvements[(row.ImprovementType:gsub("^IMPROVEMENT_Yue_CI_", "IMPROVEMENT_"))]
    if not regular then D.plot("CONVERT_SKIP",plot,"reason","no-standard"); return end
    locked(plot,function()
        ImprovementBuilder.SetImprovementType(plot,regular.Index,city:GetOwner())
        if sameCity(plot,city) and plot:GetImprovementType() == regular.Index then
            D.plot("ADOPT_OK",plot,"via",reason)
            forget(plot,data)
            print("[Yue_CI] 设施已转正",reason,city:GetOwner(),city:GetID(),plot:GetIndex(),regular.ImprovementType)
        elseif sameCity(plot,city) and plot:GetImprovementType() == -1 then
            D.plot("ADOPT_RESTORE",plot,"via",reason)
            ImprovementBuilder.SetImprovementType(plot,kind,city:GetOwner())
        end
    end)
    D.plot("ADOPT_END",plot,"via",reason)
end

local function afterSwap(id,args)
    D.log("SWAP_VERIFY","id",id,"p",args and args.Yue_CIIndex,"city",args and args.Yue_CICity,"before",args and args.Yue_CIPrevious)
    if not args or not isMajor(id) or not args.Yue_CIIndex or not args.Yue_CICity
        or not args.Yue_CIPrevious or args.Yue_CIPrevious == args.Yue_CICity then return end
    local city = Players[id]:GetCities():FindID(args.Yue_CICity)
    local plot = Map.GetPlotByIndex(args.Yue_CIIndex)
    D.plot("SWAP_BEFORE",plot,"city",args.Yue_CICity,"before",args.Yue_CIPrevious)
    if city and city:GetOwner() == id and plot and plot:GetImprovementType() == args.Yue_CIType then
        adopt(plot,city,"切换")
    end
    D.plot("SWAP_AFTER",plot,"city",args.Yue_CICity)
end

local function initialPlots(city)
    local plots = Map.GetCityPlots and Map.GetCityPlots()
    if plots and plots.GetPurchasedPlots then
        local indices = plots:GetPurchasedPlots(city)
        if indices then
            for _,index in ipairs(indices) do adopt(Map.GetPlotByIndex(index),city,"建城") end
            return
        end
    end
    -- 兼容未提供城市地块列表的游戏环境。只检查建城瞬间三环内实际归新城的地块。
    for dx=-3,3 do
        for dy=-3,3 do
            local plot = Map.GetPlotXYWithRangeCheck(city:GetX(),city:GetY(),dx,dy,3)
            if plot then adopt(plot,city,"建城") end
        end
    end
end

-- 已有建城代次的市中心可能在易主时再次收到 CityBuilt。
-- 待确认项只保存编号，避免在城市对象易主后继续使用旧对象。
local pendingFoundings, pendingFoundingCount = {}, 0
local maxPendingFoundings = 128

local function foundingKey(center,id,cityID)
    return table.concat({center:GetIndex(),id,cityID},"|")
end

local function clearFounding(key)
    if pendingFoundings[key] then
        pendingFoundings[key] = nil
        pendingFoundingCount = pendingFoundingCount - 1
    end
end

local function expireFoundings()
    local turn = Game.GetCurrentGameTurn()
    for key,item in pairs(pendingFoundings) do
        if turn > item.turn + 1 then
            D.log("FOUND_EXPIRED","center",item.center,"id",item.id,"city",item.city)
            clearFounding(key)
        end
    end
end

local function finishFounding(id,cityID,x,y,center)
    D.city("found-before",id,cityID,true,true)
    D.near(x,y,cityID)
    D.plot("FOUND_CENTER",center)
    settle(center)
    center:SetProperty(rules.occupationKey,nil)
    center:SetProperty(generationKey,(center:GetProperty(generationKey) or 0)+1)
    center:SetProperty(controlKey,nil)
    local city = CityManager.GetCityAt(x,y)
    if city and city:GetOwner() == id and isMajor(id) then initialPlots(city) end
    D.city("found-after",id,cityID,true,true)
    D.pulse("found",false)
end

local function founded(id,cityID,x,y)
    D.log("FOUNDED","id",id,"city",cityID,"x",x,"y",y)
    local center = Map.GetPlot(x,y)
    if not center or id == nil or cityID == nil then return end
    local city = CityManager.GetCityAt(x,y)
    local founder = city and city:GetOriginalOwner()
    if founder and founder >= 0 and founder ~= id then
        D.log("FOUND_SKIP_CAPTURE","center",center:GetIndex(),"id",id,"city",cityID,"founder",founder)
        return
    end
    local generation = center:GetProperty(generationKey) or 0
    if generation == 0 then
        finishFounding(id,cityID,x,y,center)
        return
    end
    -- 创始人收复与同址重建都可能出现。等同一城市加入地图后再判断。
    expireFoundings()
    local key = foundingKey(center,id,cityID)
    if pendingFoundings[key] then
        D.log("FOUND_DUPLICATE","center",center:GetIndex(),"id",id,"city",cityID)
        return
    end
    if pendingFoundingCount >= maxPendingFoundings then
        D.log("FOUND_PENDING_LIMIT","center",center:GetIndex(),"id",id,"city",cityID)
        return
    end
    pendingFoundings[key] = {center=center:GetIndex(),id=id,city=cityID,
        generation=generation,turn=Game.GetCurrentGameTurn()}
    pendingFoundingCount = pendingFoundingCount + 1
    D.log("FOUND_WAIT","center",center:GetIndex(),"id",id,"city",cityID,"generation",generation)
end

local function confirmFounding(center,id,cityID,x,y)
    if id == nil or cityID == nil then return end
    local key = foundingKey(center,id,cityID)
    local item = pendingFoundings[key]
    if not item then return end
    clearFounding(key)
    local city = CityManager.GetCityAt(x,y)
    if not city or city:GetOwner() ~= id or city:GetID() ~= cityID
        or city:GetOriginalOwner() ~= id
        or (center:GetProperty(generationKey) or 0) ~= item.generation then
        D.log("FOUND_CONFIRM_SKIP","center",center:GetIndex(),"id",id,"city",cityID)
        return
    end
    D.log("FOUND_CONFIRMED","center",center:GetIndex(),"id",id,"city",cityID)
    finishFounding(id,cityID,x,y,center)
end

local function release(plot,pillaged)
    D.plot("RELEASE_BEGIN",plot,"pillagedEvent",pillaged)
    local data = origin(plot)
    if not data then return end
    if CityManager.GetCityAt(plot:GetX(),plot:GetY()) then settle(plot); return end
    locked(plot,function()
        local retained = stillAttached(plot,data)
        D.plot("RELEASE_CHECK",plot,"attached",retained,"source",data.source,"sourceGen",data.generation,"hostAtBuild",data.host,"hostGen",data.hostGeneration)
        forget(plot,data)
        if pillaged and plot:GetImprovementType() == data.kind then
            ImprovementBuilder.SetImprovementType(plot,-1)
        end
        if retained and not assign(plot,sourceCity(data)) then
            D.plot("ASSIGN_FAILED",plot,"phase","return","source",data.source)
            print("[Yue_CI] 地块未能归还",plot:GetIndex())
        end
        D.plot("RELEASE_END",plot,"attached",retained,"source",data.source)
    end)
end

local function onChanged(x,y,kind,owner,resource,pillaged)
    if rules.byIndex[kind] then D.log("IMPROVEMENT_CHANGE","x",x,"y",y,"imp",kind,"owner",owner,"resource",resource,"pillaged",pillaged) end
    if not rules.byIndex[kind] or (pillaged ~= 1 and pillaged ~= true) then return end
    local plot = Map.GetPlot(x,y)
    if plot and plot:GetImprovementType() == kind then release(plot,true) end
end

local function onRemoved(x,y)
    local plot = Map.GetPlot(x,y)
    D.removed(plot,busy)
    if not plot or busy[plot:GetIndex()] or not plot:GetProperty(originKey) then return end
    if CityManager.GetCityAt(x,y) then settle(plot); return end
    -- 建城可能先通知设施移除，再创建市中心。先登记，等拆除动作结束后结算。
    setWaiting(plot:GetIndex(),true)
end

local function flushRemovals()
    if not next(removals) then return end
    local indices = {}
    for key in pairs(removals) do indices[#indices+1] = tonumber(key) end
    table.sort(indices)
    for _,index in ipairs(indices) do
        local plot = Map.GetPlotByIndex(index)
        local data = plot and origin(plot)
        D.plot("REMOVE_FLUSH",plot,"known",data~=nil,"busy",busy[index])
        if data and not busy[index] then
            if CityManager.GetCityAt(plot:GetX(),plot:GetY()) then
                settle(plot)
            elseif plot:GetImprovementType() == -1 then
                D.log("REMOVAL_RESOLVE","p",index)
                release(plot,false)
            elseif plot:GetImprovementType() ~= data.kind then
                forget(plot,data)
            end
        end
        setWaiting(index,nil)
    end
end

local function convert(plot, city, data)
    D.plot("CONVERT_BEGIN",plot,"source",data.source,"sourceGen",data.generation)
    local id = city:GetOwner()
    local kind = plot:GetImprovementType()
    local row = rules.byIndex[kind]
    if not row or kind ~= data.kind or plot:GetOwner() ~= id or plot:IsImprovementPillaged() then D.plot("CONVERT_SKIP",plot,"reason","owner-type-or-pillage"); return end
    local source = sourceCity(data)
    if not source or source:GetOwner() ~= id or source:GetID() ~= city:GetID() then D.plot("CONVERT_SKIP",plot,"reason","different-source"); return end
    local regular = GameInfo.Improvements[(row.ImprovementType:gsub("^IMPROVEMENT_Yue_CI_", "IMPROVEMENT_"))]
    local previous = Cities.GetPlotPurchaseCity(plot)
    if not regular or not previous or previous:GetOwner() ~= id then D.plot("CONVERT_SKIP",plot,"reason","no-target"); return end

    locked(plot, function()
        -- 直接替换设施。同步触发的移除事件由地块锁拦截，不执行掠夺归还。
        local ok, err = pcall(function()
            ImprovementBuilder.SetImprovementType(plot,regular.Index,id)
            if plot:GetImprovementType() ~= regular.Index then D.plot("CONVERT_SKIP",plot,"reason","replacement"); return end
            if not sameCity(plot,city) and not assign(plot,city) then return end
            if plot:GetImprovementType() == -1 then
                ImprovementBuilder.SetImprovementType(plot,regular.Index,id)
            end
        end)
        if ok and sameCity(plot,city) and plot:GetImprovementType() == regular.Index then
            D.plot("CONVERT_OK",plot,"source",data.source,"regular",regular.Index)
            forget(plot,data)
            print("[Yue_CI] 设施已转正",id,city:GetID(),plot:GetIndex(),regular.ImprovementType)
            return
        end
        D.plot("CONVERT_FAILED",plot,"source",data.source,"error",err)
        -- 引擎拒绝换城或替换时恢复原设施与原记录，绝不覆盖第三国地块。
        if plot:GetOwner() == id or plot:GetOwner() == -1 then
            if not sameCity(plot,previous) then assign(plot,previous) end
            if plot:GetOwner() == id and plot:GetImprovementType() ~= kind then
                ImprovementBuilder.SetImprovementType(plot,kind,id)
            end
        end
        D.plot("ROLLBACK_END",plot)
        print("[Yue_CI] 转正未完成",plot:GetIndex(),tostring(err))
    end)
end

-- 每次读档最多遍历一次地图。为旧记录补上挂靠城市的身份，此后只处理有殖民地块的原城。
local function ensureIndex()
    if origins then return end
    D.log("INDEX_BEGIN")
    origins = {}
    local width,height = Map.GetGridSize()
    for index = 0,width*height-1 do
        local plot = Map.GetPlotByIndex(index)
        if plot and rules.byIndex[plot:GetImprovementType()] then
            D.plot("INDEX_READ",plot)
            local data = origin(plot)
            if data and not data.host and stillAttached(plot,data) then
                rememberHost(data,Cities.GetPlotPurchaseCity(plot))
                saveOrigin(plot,data)
            end
            trackOrigin(plot,data,true)
        end
    end
    D.log("INDEX_END")
end

local function convertCity(city,eligible)
    if not city or not isMajor(city:GetOwner()) then return end
    local center = centerOf(city)
    if not center or center:GetOwner() ~= city:GetOwner() then return end
    ensureIndex()
    local group = origins[center:GetIndex()]
    D.log("CONVERT_GROUP","hasGroup",group~=nil,"limited",eligible~=nil)
    D.plot("GROUP_CENTER",center)
    if not group then return end
    local indices = {}
    for index in pairs(group) do
        if not eligible or eligible[tostring(index)] then indices[#indices+1] = index end
    end
    table.sort(indices)
    for _,index in ipairs(indices) do
        local plot = Map.GetPlotByIndex(index)
        local data = plot and origin(plot)
        if data and data.source == center:GetIndex() then convert(plot,city,data) end
    end
end

local settledTreaties = {}
local function cedeCity(recipient,cityID)
    if not isMajor(recipient) then D.log("CEDE_SKIP","id",recipient,"city",cityID,"reason","not-major"); return end
    local city = Players[recipient]:GetCities():FindID(cityID)
    if not city or city:GetOwner() ~= recipient then D.log("CEDE_SKIP","id",recipient,"city",cityID,"reason","not-owned"); return end
    local center = centerOf(city)
    if not center or center:GetOwner() ~= recipient or rules.occupation(city) ~= false then D.log("CEDE_SKIP","id",recipient,"city",cityID,"reason","occupation-or-center"); return end
    local key = tostring(recipient).."/"..tostring(cityID).."/"..tostring(center:GetIndex())
    if settledTreaties[key] then D.log("CEDE_SKIP","id",recipient,"city",cityID,"reason","duplicate"); return end
    D.log("CEDE_BEGIN","id",recipient,"city",cityID)
    settledTreaties[key] = true
    convertCity(city)
    D.log("CEDE_END","id",recipient,"city",cityID)
end

-- 只给事件发生当时同属接收国的设施一次转正机会。日后取得的地块不能复用本次事件。
local function qualify(center,control)
    ensureIndex()
    local eligible = {}
    for index in pairs(origins[center:GetIndex()] or {}) do
        local plot = Map.GetPlotByIndex(index)
        local data = plot and origin(plot)
        D.plot("ELIGIBILITY",plot,"id",control.owner,"city",control.city,"prior",control.prior)
        if data and data.source == center:GetIndex() and plot:GetOwner() == control.owner
            and plot:GetImprovementType() == data.kind then
            eligible[tostring(index)] = true
        end
    end
    if not next(eligible) then
        center:SetProperty(controlKey,nil)
        return
    end
    control.eligible = eligible
    control.turn = Game.GetCurrentGameTurn()
    saveControl(center,control)
end

-- 占领结束仅是必要条件。还须确认是从自由城市手中攻克，或被占领国已灭亡。
local function reviewControl(center)
    if not center then return end
    local control = getControl(center)
    if not control or not control.eligible or not isMajor(control.owner) then return end
    if Game.GetCurrentGameTurn() > control.turn + 1 then
        D.log("CONTROL_EXPIRED","id",control.owner,"city",control.city,"since",control.turn)
        center:SetProperty(controlKey,nil)
        return
    end
    if control.owner ~= center:GetOwner() then return end
    local city = CityManager.GetCityAt(center:GetX(),center:GetY())
    if not city or city:GetOwner() ~= control.owner or city:GetID() ~= control.city then return end
    local prior = Players[control.prior]
    local defeated = prior and not prior:IsAlive() and not isFree(control.prior)
    D.log("CONTROL_CHECK","id",control.owner,"city",control.city,"defeated",defeated,"free",control.fromFree,"prior",control.prior)
    D.city("review",control.owner,control.city,false,true)
    if not control.fromFree and not defeated then return end
    -- 等待明确的非占领结果，不能把缺少同步记录解释为已结束占领。
    if rules.occupation(city) ~= false then return end
    D.log("CONTROL_APPLY","id",control.owner,"city",control.city)
    center:SetProperty(controlKey,nil)
    convertCity(city,control.eligible)
end

local function reviewSources(defeatedID)
    ensureIndex()
    local sourceIDs = {}
    for index in pairs(origins) do sourceIDs[#sourceIDs+1] = index end
    table.sort(sourceIDs)
    for _,index in ipairs(sourceIDs) do
        local center = Map.GetPlotByIndex(index)
        local control = getControl(center)
        if defeatedID then D.log("DEFEAT_SOURCE","defeated",defeatedID,"center",index,"id",control and control.owner,"city",control and control.city,"prior",control and control.prior) end
        if defeatedID and control and control.prior == defeatedID and not control.fromFree
            and control.owner == center:GetOwner() and not control.eligible then
            qualify(center,control)
        end
        reviewControl(center)
    end
end

-- 攻占时只登记。游戏可能在攻占过程中改挂地块，等城市加入地图后核对。
local capturedCenters = {}

local function rehomeCaptured(center,id,cityID)
    local index = center:GetIndex()
    local capture = capturedCenters[index]
    if not capture then return end
    capturedCenters[index] = nil
    if capture.id ~= id or capture.city ~= cityID or capture.turn ~= Game.GetCurrentGameTurn() then return end
    local city = CityManager.GetCityAt(center:GetX(),center:GetY())
    if not city or city:GetOwner() ~= id or city:GetID() ~= cityID or center:GetOwner() ~= id then return end
    ensureIndex()
    local group = origins[index]
    if not group then return end
    local indices = {}
    for p in pairs(group) do indices[#indices+1] = p end
    table.sort(indices)
    for _,p in ipairs(indices) do
        local plot = Map.GetPlotByIndex(p)
        local data = plot and origin(plot)
        if data and data.source == index and data.host and data.host ~= index
            and sourceCity(data) and sameCity(plot,city)
            and plot:GetImprovementType() == data.kind and not plot:IsImprovementPillaged() then
            local hostCenter = Map.GetPlotByIndex(data.host)
            local host = hostCenter and CityManager.GetCityAt(hostCenter:GetX(),hostCenter:GetY())
            if host and host:GetOwner() == id and hostCenter:GetOwner() == id
                and (hostCenter:GetProperty(generationKey) or 0) == data.hostGeneration
                and host:GetOriginalOwner() == data.hostFounder then
                locked(plot,function()
                    D.plot("REHOME_BEGIN",plot,"source",index,"host",data.host)
                    WorldBuilder.CityManager():SetPlotOwner(plot:GetX(),plot:GetY(),id,host:GetID())
                    D.plot(sameCity(plot,host) and "REHOME_OK" or "REHOME_FAILED",plot,"source",index,"host",data.host)
                end)
            end
        end
    end
end

local function conquered(id,previous,cityID,x,y)
    D.log("CONQUER","id",id,"prior",previous,"city",cityID,"x",x,"y",y)
    D.city("conquer",id,cityID,true,true)
    D.pulse("conquer",true)
    local center = Map.GetPlot(x,y)
    if center and id ~= nil and cityID ~= nil then
        local key = foundingKey(center,id,cityID)
        if pendingFoundings[key] then
            D.log("FOUND_CANCEL_CONQUER","center",center:GetIndex(),"id",id,"city",cityID,"prior",previous)
            clearFounding(key)
        end
    end
    if not center or not previous or previous < 0 or previous == id then return end
    if not isMajor(id) then
        center:SetProperty(controlKey,nil)
        return
    end
    capturedCenters[center:GetIndex()] = {id=id,city=cityID,turn=Game.GetCurrentGameTurn()}
    local control = {owner=id,city=cityID,prior=previous,fromFree=isFree(previous)}
    if control.fromFree then
        qualify(center,control)
        reviewControl(center)
    else
        saveControl(center,control)
    end
end

local function cityAdded(id,cityID,x,y)
    D.log("CITY_ADDED","id",id,"city",cityID,"x",x,"y",y)
    D.city("added",id,cityID,true,true)
    D.pulse("added",false)
    local center = Map.GetPlot(x,y)
    if not center then return end
    rehomeCaptured(center,id,cityID)
    confirmFounding(center,id,cityID,x,y)
    if center:GetProperty(originKey) then settle(center) end
    local city = Players[id] and Players[id]:GetCities():FindID(cityID)
    if center:GetProperty(rules.occupationKey) and (not city or rules.snapshot(city) == nil) then
        center:SetProperty(rules.occupationKey,nil)
    end
    local control = getControl(center)
    if control and (isFree(id) or control.owner ~= id or control.city ~= cityID) then
        center:SetProperty(controlKey,nil)
    elseif control and control.eligible then
        reviewControl(center)
    end
end

-- 只在成交回调读取工作交易。和平、成交和占领变化必须在同一回合相互印证。
local treaties = {turn=-1}
local function currentTreaties()
    local turn = Game.GetCurrentGameTurn()
    if treaties.turn ~= turn then
        treaties = {turn=turn,peace={},enacted={},candidates={},changes={}}
    end
    return treaties
end

local function treatyPair(a,b)
    if not a or not b or a == b or not isMajor(a) or not isMajor(b) then return end
    if a > b then a,b = b,a end
    return tostring(a).."/"..tostring(b)
end

local function treatyCityKey(owner,cityID,index)
    return tostring(owner).."/"..tostring(cityID).."/"..tostring(index)
end

-- 城市编号和市中心都必须属于接收方，避免同址重建和城市易主造成误配。
local function addTreatyCandidate(state,recipient,giver,cityID,channel)
    local pair = treatyPair(recipient,giver)
    if not pair or not cityID then return end
    local city = Players[recipient]:GetCities():FindID(cityID)
    local center = city and centerOf(city)
    if not city or city:GetOwner() ~= recipient or not center or center:GetOwner() ~= recipient then
        D.log("CEDE_CANDIDATE_SKIP","recipient",recipient,"giver",giver,"city",cityID,"reason","city-or-center")
        return
    end
    local index = center:GetIndex()
    local cityKey = treatyCityKey(recipient,cityID,index)
    if settledTreaties[cityKey] then return end
    local key = pair..":"..cityKey..":"..tostring(giver)
    if not state.candidates[key] then
        state.candidates[key] = {pair=pair,recipient=recipient,giver=giver,city=cityID,index=index,key=cityKey}
        D.log("CEDE_CANDIDATE","recipient",recipient,"giver",giver,"city",cityID,"center",index,"channel",channel)
    end
end

-- 已生效条款仍可用于确认，普通城市交易和归还条款不得进入候选。
local function readTreaty(recipient,giver,turn,state)
    D.log("DEAL_QUERY","recipient",recipient,"giver",giver,"expectedTurn",turn)
    local deals = DealManager.GetPlayerDeals(recipient,giver)
    if not deals then return end
    local function inspect(item)
        D.deal(item,recipient,giver,turn)
        if item:GetType() == DealItemTypes.CITIES and item:GetSubType() == 1
            and item:GetFromPlayerID() == giver and item:GetEnactedTurn() == turn
            and (not item.GetToPlayerID or item:GetToPlayerID() == recipient) then
            addTreatyCandidate(state,recipient,giver,item:GetValueType(),"enacted")
        end
    end
    for _,deal in ipairs(deals) do
        if deal.Items then
            for item in deal:Items() do inspect(item) end
        else
            local items = deal:FindItemsByType(DealItemTypes.CITIES,1,giver)
            for _,item in ipairs(items or {}) do inspect(item) end
        end
    end
end

-- 仅在成交事件内读取双方的两个方向。工作交易本身不能证明条款已经生效。
local function readWorkingTreaty(a,b,state)
    if not DealManager.GetWorkingDeal or not DealDirection then return end
    local function read(direction,first,second)
        if direction == nil then return end
        D.log("DEAL_WORK_QUERY","direction",direction,"a",first,"b",second)
        local deal = DealManager.GetWorkingDeal(direction,first,second)
        if not deal or not deal.Items then return end
        for item in deal:Items() do
            if item:GetType() == DealItemTypes.CITIES and item:GetSubType() == 1 then
                local giver,recipient = item:GetFromPlayerID(),item:GetToPlayerID()
                if (giver == a and recipient == b) or (giver == b and recipient == a) then
                    local cityID = item:GetValueType()
                    D.log("DEAL_WORK_CEDE","giver",giver,"recipient",recipient,"city",cityID)
                    addTreatyCandidate(state,recipient,giver,cityID,"working")
                end
            end
        end
    end
    for _,direction in ipairs({DealDirection.INCOMING,DealDirection.OUTGOING}) do
        for _,ids in ipairs({{a,b},{b,a}}) do
            local ok,err = pcall(read,direction,ids[1],ids[2])
            if not ok then D.log("DEAL_WORK_ERROR","a",ids[1],"b",ids[2],"error",err) end
        end
    end
end

-- 城市占领变化前的快照必须指向出让方，变化后还须明确确认已解除占领。
local function checkTreaties(onlyPlayer)
    local state = currentTreaties()
    for pair,ids in pairs(state.peace) do
        if state.enacted[pair] and (not onlyPlayer or ids.a == onlyPlayer or ids.b == onlyPlayer) then
            local function read(a,b)
                local ok,err = pcall(readTreaty,a,b,state.turn,state)
                if not ok then
                    D.log("DEAL_ERROR","recipient",a,"giver",b,"error",err)
                    print("[Yue_CI] 无法核实割让条款",tostring(err))
                end
            end
            read(ids.a,ids.b)
            read(ids.b,ids.a)
        end
    end
    for key,item in pairs(state.candidates) do
        if (not onlyPlayer or item.recipient == onlyPlayer or item.giver == onlyPlayer)
            and state.peace[item.pair] and state.enacted[item.pair]
            and state.changes[item.key] == item.giver then
            local city = Players[item.recipient]:GetCities():FindID(item.city)
            local center = city and centerOf(city)
            if city and city:GetOwner() == item.recipient and center
                and center:GetOwner() == item.recipient and center:GetIndex() == item.index
                and rules.occupation(city) == false then
                D.log("CEDE_MATCH","recipient",item.recipient,"giver",item.giver,"city",item.city,"center",item.index)
                cedeCity(item.recipient,item.city)
                state.candidates[key] = nil
            end
        end
    end
end

local function onPeace(a,b)
    D.log("PEACE","a",a,"b",b)
    local pair = treatyPair(a,b)
    if not pair then return end
    local state = currentTreaties()
    state.peace[pair] = {a=a,b=b}
    checkTreaties(a)
end

local function onDealEnacted(a,b,...)
    D.event("DEAL_ENACTED",a,b,...)
    local pair = treatyPair(a,b)
    if not pair then return end
    local state = currentTreaties()
    state.enacted[pair] = true
    readWorkingTreaty(a,b,state)
    checkTreaties(a)
end

-- 确认玩家、城市、中心地块和回合仍匹配，过期的同步消息不得写入易主后的城市。
local function syncOccupation(sender,args)
    if not args or args.Yue_CITurn ~= Game.GetCurrentGameTurn() then D.log("OCC_SKIP","reason","stale-turn","p",args and args.Yue_CIIndex); return end
    local owner,cid,prior = args.Yue_CIOwner,args.Yue_CICity,args.Yue_CIPrior
    if not rules.canReport(sender,owner) or not cid or not prior or prior < -1 or prior == owner then D.log("OCC_SKIP","reason","sender-or-args","p",args and args.Yue_CIIndex); return end
    if prior >= 0 and not Players[prior] then D.log("OCC_SKIP","reason","prior","p",args and args.Yue_CIIndex); return end
    local city = Players[owner]:GetCities():FindID(cid)
    if not city or city:GetOwner() ~= owner then D.log("OCC_SKIP","reason","city","p",args and args.Yue_CIIndex); return end
    local center = centerOf(city)
    if not center or center:GetIndex() ~= args.Yue_CIIndex or center:GetOwner() ~= owner then D.log("OCC_SKIP","reason","center","p",args and args.Yue_CIIndex); return end
    if city.IsOccupied and city:IsOccupied() ~= (prior >= 0) then D.log("OCC_SKIP","reason","state","p",args and args.Yue_CIIndex); return end
    local value = table.concat({owner,cid,prior},"|")
    if center:GetProperty(rules.occupationKey) == value then D.log("OCC_SKIP","reason","duplicate","p",args and args.Yue_CIIndex); return end
    center:SetProperty(rules.occupationKey,value)
    local occupied,previous = rules.snapshot(city)
    D.log("OCC_SAVED","id",owner,"city",cid,"occ",occupied,"prior",previous,"center",args.Yue_CIIndex)
    print("[Yue_CI] 占领状态已同步",args.Yue_CITurn,owner,cid,occupied,previous)
    if prior < 0 then
        reviewControl(center)
        checkTreaties(owner)
    end
end
GameEvents.Yue_CI_SyncOccupation.Add(syncOccupation)

Events.DiplomacyMakePeace.Add(onPeace)
Events.DiplomacyDealEnacted.Add(onDealEnacted)
Events.CityOccupationChanged.Add(function(id,cityID)
    D.log("OCC_CHANGE","id",id,"city",cityID)
    D.city("occ-before",id,cityID,true,true)
    if not id or not Players[id] or not Players[id]:IsMajor() then return end
    local city = Players[id]:GetCities():FindID(cityID)
    if city then
        local center = centerOf(city)
        -- 先保存变化前的已确认快照，再使旧结论失效。
        local occupied,prior = rules.snapshot(city)
        if center and center:GetOwner() == id and occupied == true and prior and prior ~= id then
            local state = currentTreaties()
            state.changes[treatyCityKey(id,cityID,center:GetIndex())] = prior
            D.log("OCC_TREATY_BEFORE","id",id,"city",cityID,"center",center:GetIndex(),"prior",prior)
        end
        if center then center:SetProperty(rules.occupationKey,nil) end
        D.city("occ-invalidated",id,cityID,false,true)
    end
    checkTreaties(id)
end)

GameEvents.Yue_CI_AfterSwap.Add(afterSwap)
GameEvents.CityBuilt.Add(founded)
GameEvents.CityConquered.Add(conquered)
Events.CityAddedToMap.Add(cityAdded)
Events.PlayerDefeat.Add(function(id)
    D.log("DEFEAT","id",id)
    D.pulse("defeat-before",true)
    reviewSources(id)
    D.pulse("defeat-after",false)
end)
Events.UnitOperationDeactivated.Add(function(id,unitID,operation)
    if operation==UnitOperationTypes.REMOVE_IMPROVEMENT then D.log("REMOVE_FINISH","id",id,"unit",unitID) end
    if operation == UnitOperationTypes.REMOVE_IMPROVEMENT then flushRemovals() end
end)
Events.PlayerTurnDeactivated.Add(function(id)
    D.log("PLAYER_END","id",id)
    flushRemovals()
    D.pulse("player-end",false)
end)
GameEvents.Yue_CI_BeforeBuild.Add(beforeBuild)
Events.TurnBegin.Add(function()
    expireFoundings()
    D.log("TURN_BEGIN")
    D.pulse("turn-before",true)
    pending = {}
    flushRemovals()
    reviewSources()
    checkTreaties()
    D.pulse("turn-after",false)
    D.log("TURN_RESET","turn",Game.GetCurrentGameTurn())
    settledTreaties = {}
end)
Events.ImprovementAddedToMap.Add(onBuilt)
Events.ImprovementChanged.Add(onChanged)
Events.ImprovementRemovedFromMap.Add(onRemoved)
D.bind("PlayerTurnActivated",function(id)
    D.log("PLAYER_BEGIN","id",id)
    D.capital(id)
    D.pulse("player-begin",false)
end)
print("[Yue_CI] Yue Colonial Improvements 已载入")
