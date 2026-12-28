-- 殖民设施实测日志。关闭后重新载入游戏即可，三个环境共用此开关。
local ENABLED = true

function Yue_CITrace(layer)
    local noop = function() end
    local D = {log=noop, plot=noop, city=noop, event=noop, pulse=noop, menu=noop, deal=noop, bind=noop, target=noop, capital=noop, removed=noop, unit=noop, near=noop}
    if not ENABLED then return D end
    local serial, faults = 0, {}
    local function turn() return Game and Game.GetCurrentGameTurn and Game.GetCurrentGameTurn() or -1 end
    local function word(v)
        if v == nil then return "-" end
        if type(v) == "table" or type(v) == "userdata" then return type(v) end
        local s = tostring(v):gsub("%s+","_")
        if #s > 220 then return s:sub(1,215) .. "~cut" end
        return s
    end
    local function write(event,...)
        serial = serial + 1
        local a = {"[Yue_CI-D1]", "layer="..layer, "seq="..serial, "t="..turn(), "event="..event}
        for i=1,select("#",...),2 do
            a[#a+1] = word(select(i,...)).."="..word(select(i+1,...))
        end
        print(table.concat(a," "))
    end
    -- 诊断异常隔离。同一类错误只报前三次，避免不可用的界面接口刷屏。
    local function safe(name,fn)
        return function(...)
            local ok,err=pcall(fn,...)
            if not ok then
                faults[name]=(faults[name] or 0)+1
                if faults[name]<=3 then
                    pcall(print,"[Yue_CI-D1] layer="..layer.." event=PROBE_ERROR probe="..name.." error="..word(err))
                end
            end
        end
    end
    D.log=safe("log",write)
    local function read(obj,key,...)
        if obj and obj[key] then
            local ok,result=pcall(obj[key],obj,...)
            if ok then return result end
            return "error"
        end
        return nil
    end
    local function location(c)
        if c then return Map.GetPlot(c:GetX(),c:GetY()) end
    end
    local function number(c) return c and c:GetID() end
    local function capital(id)
        if id and id>=0 and Players[id] then return Players[id]:GetCities():GetCapitalCity() end
    end
    -- 只存编号和标量。不能把易主前的城市对象留给下一次回调使用。
    local tiles, cities, recent = {},{},{}
    -- 仅保留仍需按发布帧采样的城市。
    local publishing, cleanupTurn = {}, nil
    local tileCount,cityCount=0,0
    local function snapshot(event,p,...)
        if not p then write(event,"p","missing",...);return end
        local index,owner=p:GetIndex(),p:GetOwner()
        local raw=p:GetProperty("Yue_CI_Origin")
        local host
        if owner>=0 then host=Cities.GetPlotPurchaseCity(p) end
        local h=location(host)
        local k=read(p,"GetImprovementType")
        local imp=type(k)=="number" and k>=0 and GameInfo.Improvements[k]
        local res=read(p,"GetResourceType")
        local row=res and GameInfo.Resources[res]
        local pillaged,builder=read(p,"IsImprovementPillaged"),read(p,"GetImprovementOwner")
        local current=table.concat({word(owner),word(number(host)),word(read(h,"GetIndex")),word(k),word(raw),
            word(pillaged),word(builder)},"/")
        if layer=="GP" and (raw or tiles[index] or (imp and imp.ImprovementType:match("^IMPROVEMENT_Yue_CI_"))) then
            local old=tiles[index]
            if not old and tileCount<512 then
                old={};tiles[index]=old;tileCount=tileCount+1
            elseif not old then write("WATCH_LIMIT","p",index) end
            if old then
                if raw then old.expires=nil elseif not old.expires then old.expires=turn()+2 end
                if event=="TILE_DELTA" and old.last==current then return end
                old.last=current
            end
        end
        write(event,"p",index,"x",p:GetX(),"y",p:GetY(),"owner",owner,"host",number(host),
            "hostCenter",read(h,"GetIndex"),"imp",k,"type",imp and imp.ImprovementType or "-",
            "builder",builder,"pillaged",pillaged,
            "res",row and row.ResourceType or res,"origin",raw,...)
    end
    D.plot=safe("plot",snapshot)
    D.target=safe("target",function(p,c)
        write("ASSIGN_BEGIN","p",p:GetIndex(),"to",read(c,"GetOwner"),"city",number(c),
            "center",read(location(c),"GetIndex"),"unowned",c==nil)
        D.plot("ASSIGN_PRE",p)
    end)
    D.removed=safe("removed",function(p,locks)
        if p and (p:GetProperty("Yue_CI_Origin") or tiles[p:GetIndex()] or locks[p:GetIndex()]) then
            D.plot("REMOVE_EVENT",p,"busy",locks[p:GetIndex()])
        end
    end)
    D.unit=safe("unit",function(u,p)
        write("BUILD_CLICK","unit",read(u,"GetID"),"id",read(u,"GetOwner"),"charges",read(u,"GetBuildCharges"),
            "p",read(p,"GetIndex"),"moves",read(u,"GetMovesRemaining"))
    end)
    D.capital=safe("capital",function(id)
        local c=capital(id)
        if c then write("CAP_CHECK","id",id,"city",number(c),"center",read(location(c),"GetIndex")) end
    end)
    -- 额外记录三环内仍挂在其他城市的殖民设施。仅建城时读取，不因此触发接管。
    D.near=safe("near",function(x,y,cid)
        if not Map.GetPlotXYWithRangeCheck then return end
        for dx=-3,3 do
            for dy=-3,3 do
                local p=Map.GetPlotXYWithRangeCheck(x,y,dx,dy,3)
                if p and p:GetProperty("Yue_CI_Origin") then D.plot("FOUND_NEAR",p,"newCity",cid) end
            end
        end
    end)
    local function pollTiles(reason,all)
        for i,watched in pairs(tiles) do
            if watched.expires and turn()>watched.expires then
                tiles[i]=nil;tileCount=tileCount-1
            else
                D.plot(all and "TILE_CHECK" or "TILE_DELTA",Map.GetPlotByIndex(i),"via",reason)
            end
        end
    end
    -- 分别观测城市人口、领土清单、首都、占领与地块属性。按编号排序便于逐项比较。
    local function citySample(reason,id,cid,watch,force)
        if id==nil or id<0 or not Players[id] or cid==nil then return end
        local key=tostring(id).."/"..cid
        local entry=cities[key]
        if watch and not entry then
            if cityCount>=128 then write("CITY_WATCH_LIMIT","id",id,"city",cid)
            else entry={};cities[key]=entry;cityCount=cityCount+1 end
        end
        if watch and entry then
            entry.untilTurn=turn()+2;entry.frames=0;publishing[key]=entry
        end
        local c=Players[id]:GetCities():FindID(cid)
        if not c then
            if force or not entry or entry.last~="gone" then write("CITY_ABSENT","via",reason,"id",id,"city",cid,"center",entry and entry.center) end
            if entry then entry.last="gone" end
            return
        end
        local center=location(c)
        local cap=capital(id)
        local pop=read(c,"GetPopulation")
        local occ=read(c,"IsOccupied")
        local previous=read(c,"GetOwnerBeforeOccupation")
        local saved=read(center,"GetProperty","Yue_CI_OccupationV1")
        local ctrl=read(center,"GetProperty","Yue_CI_OccupationSource")
        local indices=Map.GetCityPlots and read(Map.GetCityPlots(),"GetPurchasedPlots",c)
        local list,colonies={},{}
        local scope="unavailable"
        local function add(n,p)
            list[#list+1]=n
            p=p or Map.GetPlotByIndex(n)
            if p and p:GetProperty("Yue_CI_Origin") then colonies[#colonies+1]=n end
        end
        if type(indices)=="table" then
            for _,n in pairs(indices) do
                if type(n)=="number" then add(n) end
            end
            if #list>0 then scope="full" end
        end
        -- 玩法层可能没有 GetPurchasedPlots。仅对当前采样城市检查三环内的地块。
        -- 三环外的领土不在此清单中，数量也只代表这个范围。
        if scope~="full" and layer=="GP" and center and Map.GetPlotXYWithRangeCheck
            and Cities and Cities.GetPlotPurchaseCity then
            list,colonies={},{}
            local seen={}
            local x,y,centerIndex=center:GetX(),center:GetY(),read(center,"GetIndex")
            local ok=pcall(function()
                for dx=-3,3 do
                    for dy=-3,3 do
                        local p=Map.GetPlotXYWithRangeCheck(x,y,dx,dy,3)
                        if p and p:GetOwner()==id and not seen[p:GetIndex()] then
                            seen[p:GetIndex()]=true
                            local host=Cities.GetPlotPurchaseCity(p)
                            if host and host:GetOwner()==id and host:GetID()==cid
                                and read(location(host),"GetIndex")==centerIndex then
                                add(p:GetIndex(),p)
                            end
                        end
                    end
                end
            end)
            if ok and #list>0 then scope="radius3"
            else list,colonies={},{} end
        end
        table.sort(list);table.sort(colonies)
        local count=scope~="unavailable" and #list or "NA"
        local sig=table.concat({word(read(center,"GetIndex")),word(pop),word(occ),word(saved),word(ctrl),
            word(number(cap)),word(scope),word(count),table.concat(list,","),table.concat(colonies,",")},"/")
        if entry then
            if not force and entry.last==sig then return end
            entry.last=sig;entry.center=read(center,"GetIndex")
        end
        write("CITY","via",reason,"id",id,"city",cid,"center",read(center,"GetIndex"),"pop",pop,
            "capital",number(cap),"capCenter",read(location(cap),"GetIndex"),"founder",read(c,"GetOriginalOwner"),
            "gen",read(center,"GetProperty","Yue_CI_Generation"),"occ",occ,"prior",previous,
            "saved",saved,"control",ctrl,"scope",scope,"count",count,"colonies",table.concat(colonies,","))
        for first=1,#list,18 do
            write("LAND","via",reason,"id",id,"city",cid,"center",read(center,"GetIndex"),
                "scope",scope,"start",first,"plots",table.concat(list,",",first,math.min(first+17,#list)))
        end
        for _,n in ipairs(colonies) do D.plot("CITY_COLONY",Map.GetPlotByIndex(n),"via",reason,"city",cid) end
    end
    D.city=safe("city",citySample)
    D.pulse=safe("pulse",function(reason,all)
        if reason~="publish" then pollTiles(reason,all) end
        local now=turn()
        -- 回合变化或显式复查时清理完整观察表中的过期项。
        if cleanupTurn~=now or reason~="publish" then
            for key,e in pairs(cities) do
                if now>e.untilTurn then
                    cities[key]=nil;publishing[key]=nil;cityCount=cityCount-1
                elseif reason~="publish" then
                    local id,cid=key:match("^(%d+)/(%d+)$")
                    D.city(reason,tonumber(id),tonumber(cid),false,all)
                end
            end
            cleanupTurn=now
        end
        if reason=="publish" then
            for key,e in pairs(publishing) do
                e.frames=e.frames+1
                local f=e.frames
                if f<=8 or f==16 or f==32 or f==64 or f==128 then
                    local id,cid=key:match("^(%d+)/(%d+)$")
                    D.city("publish"..f,tonumber(id),tonumber(cid),false,all)
                end
                -- 最后一帧后停止空转，新的事件仍可重新启动观察。
                if f>=128 then publishing[key]=nil end
            end
        end
    end)
    D.event=safe("event",function(name,...)
        local a={}
        for i=1,math.min(select("#",...),12) do a[i]=word(select(i,...)) end
        write(name,"args",table.concat(a,","))
    end)
    D.deal=safe("deal",function(item,a,b,t)
        if item:GetType()==DealItemTypes.CITIES then
            write("CITY_DEAL","recipient",a,"giver",b,"expectedTurn",t,"sub",read(item,"GetSubType"),
                "from",read(item,"GetFromPlayerID"),"to",read(item,"GetToPlayerID"),
                "enacted",read(item,"GetEnactedTurn"),"city",read(item,"GetValueType"))
        end
    end)
    -- 面板每次刷新可能重复评估同一动作。仅压缩连续完全相同的判定。
    D.menu=safe("menu",function(id,p,row,reason,confirmed)
        local i=read(p,"GetIndex")
        local k=row and row.ImprovementType or "?"
        local token=table.concat({word(turn()),word(id),word(i),word(reason),word(confirmed)},"/")
        if layer=="UI" and recent[k]==token then return end
        recent[k]=token
        write("RULE","id",id,"p",i,"action",k,"result",reason,"confirmed",confirmed,"owner",read(p,"GetOwner"),
            "resource",read(p,"GetResourceType"))
    end)
    D.bind=safe("bind",function(name,callback)
        local ev=Events[name]
        if ev and ev.Add then ev.Add(safe(name,callback));write("BOUND","name",name)
        else write("UNAVAILABLE","name",name) end
    end)
    D.log("BOOT","version",1)
    if layer~="PLOT" then
        -- 仅记录单位指令的起止，不逐格跟踪路径。利用同一回合的序号对照建城和动画队列。
        local function operation(stage,id,unit,op)
            local types=UnitOperationTypes
            if op==nil or not types then return end
            local name
            if op==types.FOUND_CITY then name="FOUND_OP"
            elseif op==types.MOVE_TO then name="MOVE_OP"
            elseif op==types.AIR_ATTACK or op==types.RANGE_ATTACK then name="ATTACK_OP"
            elseif op==types.BUILD_IMPROVEMENT then name="BUILD_OP"
            elseif op==types.REMOVE_IMPROVEMENT then name="REMOVE_OP"
            elseif op==types.PILLAGE then name="PILLAGE_OP" end
            if not name then return end
            if name=="MOVE_OP" or name=="ATTACK_OP" then
                if layer~="UI" or id~=Game.GetLocalPlayer() then return end
            end
            write(name,"stage",stage,"id",id,"unit",unit,"operation",op)
            if stage=="end" and name=="FOUND_OP" then D.pulse("found-op-end",true) end
        end
        D.bind("UnitOperationStarted",function(...) operation("begin",...) end)
        D.bind("UnitOperationDeactivated",function(...) operation("end",...) end)
        D.bind("CityTileOwnershipChanged",function(id,cid,...)
            D.event("TILE_OWNER",id,cid,...)
            if layer=="GP" or cities[tostring(id).."/"..tostring(cid)] then D.city("tile-owner",id,cid,false,false) end
            if layer=="GP" and tileCount>0 then pollTiles("tile-owner",false) end
        end)
        D.bind("CityPopulationChanged",function(id,cid,...)
            D.event("POPULATION",id,cid,...)
            D.city("population",id,cid,false,false)
        end)
        D.bind("CapitalCityChanged",function(...) D.event("CAPITAL",...);D.pulse("capital",true) end)
        D.bind("CityRemovedFromMap",function(...) D.event("CITY_REMOVED",...) end)
        D.bind("CityRazed",function(...) D.event("RAZED",...) end)
    end
    if layer=="UI" then
        D.bind("GameCoreEventPublishComplete",function() D.pulse("publish",false) end)
        D.bind("PlayerDefeat",function(...) D.event("DEFEAT",...) end)
        D.bind("DiplomacyMakePeace",function(...) D.event("PEACE",...) end)
        D.bind("DiplomacyDealEnacted",function(...) D.event("DEAL_ENACTED",...) end)
        D.bind("LocalPlayerTurnBegin",function() D.pulse("local-turn",true) end)
    end
    return D
end
