# Yue Colonial Improvements

《文明 VI》独立模组。建造者可以在无主地或本国正在占领的外国城市中，开采符合条件的奢侈品和已揭露的战略资源。支持矿山、采石场、营地、牧场、种植园、农场、渔船、油井和海上石油钻机。

建成后，地块划给当时的首都。迁都不会迁移已有的殖民地块。掠夺或拆除设施后，地块回到原城。原来无主或原城已毁时，地块恢复无主。新城实际取得的地块和手动换入的地块可转为常规设施。详见[玩法说明](殖民改良设施-规则说明.html)和[实测记录](TESTING.md)。

## 从源码安装

1. 准备《文明 VI》本体和 Python 3.11 或更高版本。在仓库根目录执行下列命令，把示例路径改为本机游戏的 Base 目录。
2. 确认检查通过后，把整个 `YueColonialImprovements` 子目录放在游戏用户目录的 `Mods` 文件夹中。不要把仓库根目录当作模组文件夹。
3. 在“额外内容”启用 **Yue Colonial Improvements**，与创意工坊的 Foreign Resource Extraction 3.0 择一。本版使用 `Yue_CI` 前缀标识改良设施和地块记录。请新开一局，旧内测存档中的殖民设施及原属记录无法直接沿用。

```powershell
$base = "D:/SteamLibrary/steamapps/common/Sid Meier's Civilization VI/Base"
python -B tools/generate_art.py --base $base
python -B tools/generate_art.py --base $base --check
```

首次生成会写入 `ArtDefs/Improvements.artdef`、`ArtDefs/Farms.artdef` 和 `Yue_CI.dep`，已有文件不会被覆盖。模组通过 `UpdateArt` 加载这三份文件，九种殖民改良设施分别沿用同类常规设施的模型、动画和战略视图。游戏运行时不需要 Python 或原版模组。第三方资源扩展可选，若当前规则没有合适的农场资源，殖民农场会从建造列表和文明百科中隐藏。

## 测试与诊断

```powershell
$env:CIV6_BASE = $base
uv run --no-project --with lupa python -B tools/run_tests.py
python -B Yue_CI_monitor.py --follow --seconds 1800 --alerts
```

诊断版默认启用日志。将 `Yue_CI_Trace.lua` 顶部的 `ENABLED` 设为 `false` 并重载，可关闭详细采样。玩法层的 `scope=radius3` 仅统计三环内由目标城市管辖的地块。远处的殖民地块请按地块编号追踪。[测试清单](殖民改良设施-实机测试清单.md)列出了各项操作与验收目标。

## 来源

本项目基于 liam 的 [Foreign Resource Extraction 3.0](https://steamcommunity.com/sharedfiles/filedetails/?id=2925050670) 的玩法构想，由 Yuna 维护。游戏本体、美术和第三方模组的权利归各自权利人。仓库仅提供生成美术定义的工具，生成时从本机游戏目录读取，不上传游戏文件。

## 许可证

本项目中有权授权的代码和文档采用 [MIT + NO CLAUDE 1.0](LICENSE)（LicenseRef-MITNC-1.0）。这是一种带有排除条款的源码可见许可，具体排除范围和权利保留见许可证第 2 条。

许可证正文来自 [the-shop/mitnc 的 MITNC-1.0 版本](https://github.com/the-shop/mitnc/blob/main/versions/MITNC-1.0/LICENSE)，按[官方使用说明](https://github.com/the-shop/mitnc)替换版权声明。游戏、原模组及其他第三方内容的权利归各自权利人，继续适用其原有条款。
