-- 保留原地块面板的换地请求。只有点击殖民设施才追加一次同步核验。
if Modding.IsModActive("202b3c03-181f-4f52-ba68-de0f21ead438") then
    include("PlotInfo_DDRY")
end
if not OnClickSwapTile then include("PlotInfo") end
local swap = OnClickSwapTile
include("YFRE_Trace")
local D = YFRETrace("PLOT")
function OnClickSwapTile(index)
    local city = UI.GetHeadSelectedCity()
    local plot = Map.GetPlotByIndex(index)
    local player = Game.GetLocalPlayer()
    local row = plot and GameInfo.Improvements[plot:GetImprovementType()]
    local args
    if city and city:GetOwner() == player and plot and plot:GetOwner() == player
        and row and row.ImprovementType:match("^IMPROVEMENT_YFRE_") then
        local before = Cities.GetPlotPurchaseCity(plot)
        if before and before:GetOwner() == player and before:GetID() ~= city:GetID() then
            args = {OnStart="YFRE_AfterSwap",YFREIndex=index,YFRECity=city:GetID(),
                YFREPrevious=before:GetID(),YFREType=row.Index}
        end
    end
    if args then D.plot("SWAP_CLICK",plot,"id",player,"city",args.YFRECity,"before",args.YFREPrevious) end
    local result = swap(index)
    if args then D.plot("SWAP_SENT",plot,"city",args.YFRECity,"result",result) end
    if args then UI.RequestPlayerOperation(player,PlayerOperations.EXECUTE_SCRIPT,args) end
    return result
end
print("[YFRE] 换地核验已载入")
