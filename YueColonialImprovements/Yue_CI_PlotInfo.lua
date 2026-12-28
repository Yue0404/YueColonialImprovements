-- 保留原地块面板的换地请求。只有点击殖民设施才追加一次同步核验。
if Modding.IsModActive("202b3c03-181f-4f52-ba68-de0f21ead438") then
    include("PlotInfo_DDRY")
end
if not OnClickSwapTile then include("PlotInfo") end
local swap = OnClickSwapTile
include("Yue_CI_Trace")
local D = Yue_CITrace("PLOT")
function OnClickSwapTile(index)
    local city = UI.GetHeadSelectedCity()
    local player = city and Game.GetLocalPlayer()
    local plot = city and city:GetOwner() == player and Map.GetPlotByIndex(index)
    local args
    if plot and plot:GetOwner() == player then
        local row = GameInfo.Improvements[plot:GetImprovementType()]
        if row and row.ImprovementType:match("^IMPROVEMENT_Yue_CI_") then
            local before = Cities.GetPlotPurchaseCity(plot)
            if before and before:GetOwner() == player and before:GetID() ~= city:GetID() then
                args = {OnStart="Yue_CI_AfterSwap",Yue_CIIndex=index,Yue_CICity=city:GetID(),
                    Yue_CIPrevious=before:GetID(),Yue_CIType=row.Index}
            end
        end
    end
    if args then D.plot("SWAP_CLICK",plot,"id",player,"city",args.Yue_CICity,"before",args.Yue_CIPrevious) end
    local result = swap(index)
    if args then D.plot("SWAP_SENT",plot,"city",args.Yue_CICity,"result",result) end
    if args then UI.RequestPlayerOperation(player,PlayerOperations.EXECUTE_SCRIPT,args) end
    return result
end
print("[Yue_CI] 换地核验已载入")
