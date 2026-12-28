"""从本机文明 VI 的 Base 文件生成本项目的美术定义。"""

from __future__ import annotations

import argparse
from copy import deepcopy
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

MOD_ID = "16d60873-2708-4bb8-a1f2-7eac98ed42fa"
KINDS = (
    "MINE", "PASTURE", "OIL_WELL", "OFFSHORE_OIL_RIG", "FARM",
    "FISHING_BOATS", "PLANTATION", "CAMP", "QUARRY",
)
FARM_VARIANT_COUNT = 12
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "YueColonialImprovements"


def required(element: ET.Element, path: str) -> ET.Element:
    """缺少预期结构时停止生成，避免输出不完整的文件。"""
    result = element.find(path)
    if result is None:
        raise ValueError(f"输入 XML 缺少 {path}")
    return result


def named_collection(element: ET.Element, name: str) -> ET.Element:
    for collection in element.findall("Element"):
        label = collection.find("m_CollectionName")
        if label is not None and label.get("text") == name:
            return collection
    raise ValueError(f"输入 XML 缺少集合 {name}")


def make_artdef(base: Path) -> ET.Element:
    root = ET.parse(base / "ArtDefs" / "Improvements.artdef").getroot()
    if root.tag != "AssetObjects..ArtDefSet":
        raise ValueError("改良设施美术定义的根节点不正确")
    collection = named_collection(required(root, "m_RootCollections"), "Improvement")
    originals = {}
    for element in collection.findall("Element"):
        name = required(element, "m_Name").get("text")
        originals[name] = element
        collection.remove(element)
    for kind in KINDS:
        name = "IMPROVEMENT_" + kind
        if name not in originals:
            raise ValueError(f"本机游戏缺少 {name}")
        element = deepcopy(originals[name])
        # 完整保留官方的动画、音频、战略视图和其他子集合。
        required(element, "m_Name").set("text", "IMPROVEMENT_Yue_CI_" + kind)
        collection.append(element)
    return root


def make_farms(base: Path) -> ET.Element:
    """为殖民农田复用官方各时代和作物的立体农田定义。"""
    root = ET.parse(base / "ArtDefs" / "Farms.artdef").getroot()
    if root.tag != "AssetObjects..ArtDefSet" or required(root, "m_TemplateName").get("text") != "Farms":
        raise ValueError("农场美术定义的根节点不正确")
    collections = required(root, "m_RootCollections")
    farms = named_collection(collections, "Farms")
    variants = []
    for original in farms.findall("Element"):
        values = required(original, "m_Fields/m_Values").findall("Element")
        references = [
            value for value in values
            if value.find("m_ParamName") is not None
            and value.find("m_ParamName").get("text") == "Improvement"
        ]
        if len(references) != 1:
            raise ValueError("农场的设施引用结构已变化")
        if required(references[0], "m_ElementName").get("text") != "IMPROVEMENT_FARM":
            continue
        variant = deepcopy(original)
        name = required(variant, "m_Name")
        name.set("text", "Yue_CI_" + name.get("text", ""))
        for value in required(variant, "m_Fields/m_Values").findall("Element"):
            param = value.find("m_ParamName")
            if param is not None and param.get("text") == "Improvement":
                required(value, "m_ElementName").set("text", "IMPROVEMENT_Yue_CI_FARM")
        variants.append(variant)
    if len(variants) != FARM_VARIANT_COUNT or len({required(v, "m_Name").get("text") for v in variants}) != len(variants):
        raise ValueError("官方农场变体数量或名称已变化")
    # 保留集合结构，避免重定义本体的地块、作物和全局设置。
    for collection in collections.findall("Element"):
        for element in collection.findall("Element"):
            collection.remove(element)
    farms.extend(variants)
    return root


def make_dep(base: Path) -> ET.Element:
    root = ET.parse(base / "Civ6.dep").getroot()
    if root.tag != "AssetObjects..GameDependencyData":
        raise ValueError("游戏依赖定义的根节点不正确")
    identity = required(root, "ID")
    required(identity, "name").set("text", "YueColonialImprovements")
    required(identity, "id").set("text", MOD_ID)
    art = required(root, "ArtDefDependencies")
    art.clear()
    item = ET.SubElement(art, "Element")
    ET.SubElement(item, "ArtDefPath", text="Improvements.artdef")
    art_paths = ET.SubElement(item, "ArtDefDependencyPaths")
    # 官方定义引用已有的地标和战略视图。
    for name in ("Landmarks.artdef", "StrategicView.artdef"):
        ET.SubElement(art_paths, "Element", text=name)

    farm = ET.SubElement(art, "Element")
    ET.SubElement(farm, "ArtDefPath", text="Farms.artdef")
    farm_paths = ET.SubElement(farm, "ArtDefDependencyPaths")
    for name in ("Farms.artdef", "Resources.artdef", "Eras.artdef", "Improvements.artdef"):
        ET.SubElement(farm_paths, "Element", text=name)

    systems = required(root, "SystemDependencies")
    found_landmarks = False
    found_camera = False
    for system in list(systems):
        name = required(system, "ConsumerName").get("text")
        if name == "IconManager":
            systems.remove(system)
            continue
        paths = required(system, "ArtDefDependencyPaths")
        paths.clear()
        if name in ("Landmarks", "StrategicView_Sprite", "Improvements",
                    "WorldView_Translate", "StrategicView_Translate", "Audio",
                    "IndirectGrid", "UnitSimulation"):
            for path in ("Improvements.artdef", "Landmarks.artdef"):
                ET.SubElement(paths, "Element", text=path)
        if name == "Farms":
            for path in ("Farms.artdef", "Improvements.artdef"):
                ET.SubElement(paths, "Element", text=path)
        if name == "Landmarks":
            found_landmarks = True
        if name == "Water":
            libraries = required(system, "LibraryDependencies")
            for library in list(libraries):
                if library.get("text") == "SkyBoxTexture":
                    libraries.remove(library)
        if name == "Camera":
            found_camera = True
            # 补充屏幕洗色的依赖项，沿用本项目已有的定义。
            screen = ET.Element("Element")
            ET.SubElement(screen, "ConsumerName", text="ScreenWashEffects")
            ET.SubElement(screen, "ArtDefDependencyPaths")
            libraries = ET.SubElement(screen, "LibraryDependencies")
            ET.SubElement(libraries, "Element", text="ColorKey")
            ET.SubElement(screen, "LoadsLibraries").text = "true"
            systems.insert(list(systems).index(system), screen)
            required(system, "LibraryDependencies").clear()
            required(system, "LoadsLibraries").text = "false"
    if not found_landmarks or not found_camera:
        raise ValueError("游戏系统依赖结构已变化")
    libraries = required(root, "LibraryDependencies")
    for library in list(libraries):
        name = required(library, "LibraryName").get("text")
        if name == "CameraAnimation":
            libraries.remove(library)
            continue
        required(library, "PackageDependencies").clear()
    return root


def render(base: Path) -> dict[str, bytes]:
    trees = {
        "ArtDefs/Improvements.artdef": make_artdef(base),
        "ArtDefs/Farms.artdef": make_farms(base),
        "Yue_CI.dep": make_dep(base),
    }
    result = {}
    for name, root in trees.items():
        ET.indent(root, space="  ")
        result[name] = ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
    return result


def structure(element: ET.Element) -> tuple:
    """比较 XML 内容，忽略缩进和属性顺序。"""
    return (
        element.tag, tuple(sorted(element.attrib.items())),
        (element.text or "").strip(), tuple(structure(child) for child in element),
    )


def check_files(output: Path, files: dict[str, bytes]) -> bool:
    for name, content in files.items():
        path = output / name
        try:
            actual = structure(ET.parse(path).getroot())
            expected = structure(ET.fromstring(content))
        except (OSError, ET.ParseError) as error:
            print(f"无法核对 {path}：{error}", file=sys.stderr)
            return False
        if actual != expected:
            print(f"结构不同 {path}", file=sys.stderr)
            return False
        print(f"结构一致 {path}")
    return True


def write_files(output: Path, base: Path, files: dict[str, bytes]) -> None:
    output = output.resolve()
    base = base.resolve()
    if output == base or base in output.parents:
        raise ValueError("输出目录不能位于游戏 Base 目录内")
    targets = [output / name for name in files]
    for target in targets:
        # 拒绝通过符号链接写到指定输出目录之外。
        if not target.resolve().is_relative_to(output):
            raise ValueError(f"输出路径越界 {target}")
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"已存在，拒绝覆盖 {target}")
    created = []
    try:
        for name, content in files.items():
            target = output / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                created.append(target)
                stream.write(content)
    except OSError:
        # 只清理由本次调用成功新建的文件。
        for target in created:
            target.unlink()
        raise
    for target in created:
        print(f"已生成 {target}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True, help="文明 VI 安装目录下的 Base")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT,
                        help="输出模组目录，默认使用项目中的模组目录")
    parser.add_argument("--check", action="store_true", help="只读比较生成结果，不写文件")
    args = parser.parse_args()
    try:
        files = render(args.base)
        if args.check:
            return 0 if check_files(args.output, files) else 1
        write_files(args.output, args.base, files)
    except (OSError, ValueError, ET.ParseError) as error:
        print(f"生成失败　{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
