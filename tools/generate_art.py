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
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "YunaForeignResources"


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
        required(element, "m_Name").set("text", "IMPROVEMENT_YFRE_" + kind)
        children = required(element, "m_ChildCollections")
        if kind in ("OIL_WELL", "OFFSHORE_OIL_RIG"):
            # 沿用殖民设施使用的战略视图顺序和标记。
            strategic = named_collection(children, "StrategicView")
            entries = strategic.findall("Element")
            if len(entries) != 2:
                raise ValueError(f"{name} 的战略视图结构已变化")
            for entry in entries:
                strategic.remove(entry)
                flag = required(entry, "m_Fields/m_Values/Element/m_CollectionIsLocked")
                flag.text = "false"
            for entry in reversed(entries):
                strategic.append(entry)
            landmark = named_collection(children, "Landmark")
            required(landmark, "Element/m_Name").set("text", "Landmark1")
        if kind == "FISHING_BOATS":
            audio = named_collection(children, "Audio")
            for entry in audio.findall("Element"):
                audio.remove(entry)
        collection.append(element)
    return root


def make_dep(base: Path) -> ET.Element:
    root = ET.parse(base / "Civ6.dep").getroot()
    if root.tag != "AssetObjects..GameDependencyData":
        raise ValueError("游戏依赖定义的根节点不正确")
    identity = required(root, "ID")
    required(identity, "name").set("text", "YunaForeignResources")
    required(identity, "id").set("text", MOD_ID)
    art = required(root, "ArtDefDependencies")
    art.clear()
    item = ET.SubElement(art, "Element")
    ET.SubElement(item, "ArtDefPath", text="Improvements.artdef")
    ET.SubElement(item, "ArtDefDependencyPaths")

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
            ET.SubElement(paths, "Element", text="Improvements.artdef")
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
    trees = {"ArtDefs/Improvements.artdef": make_artdef(base), "YFRE.dep": make_dep(base)}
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
