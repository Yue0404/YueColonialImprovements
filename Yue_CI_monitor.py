"""只读查看《文明 VI》殖民改良设施实测日志。默认汇总，--follow 从当前位置接收新行。"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

MARK = "[Yue_CI-D1] "
LOG = Path("Firaxis Games/Sid Meier's Civilization VI/Logs/Lua.log")
DEFAULT = Path.home() / "AppData/Local" / LOG
if not DEFAULT.parent.is_dir() and "LOCALAPPDATA" in os.environ:
    DEFAULT = Path(os.environ["LOCALAPPDATA"]) / LOG
ALERTS = {"PROBE_ERROR", "HANDLER_ERROR", "DEAL_ERROR", "ASSIGN_FAILED", "CONVERT_FAILED",
          "WATCH_LIMIT", "CITY_WATCH_LIMIT", "LEGACY_INVALID", "ADOPT_RESTORE", "UNAVAILABLE",
          "RUNTIME_ERROR", "ORIGINAL_WARNING", "SEQ_GAP", "TRUNCATED", "UNPARSED",
          "SWAP_WAIT", "OCC_PENDING", "LAND_LATE", "LOG_RESET", "NO_RETURN"}
CATEGORIES = {
    "build": r"RULE|PANEL|BUILD|ASSIGN|ORIGIN|REENTRY",
    "found": r"FOUND|LAND|CITY|TILE|POPULATION|SETTLE|ADOPT|MOVE_OP|ATTACK_OP",
    "capital": r"CAP|CITY|TILE|CONQUER|DEFEAT|RAZED|ORIGIN|INDEX",
    "return": r"RELEASE|REMOVE|REMOVAL|ASSIGN|IMPROVEMENT|ORIGIN|NO_RETURN",
    "swap": r"SWAP|ADOPT|TILE|LAND|CITY|CONVERT",
    "treaty": r"DEAL|PEACE|OCC|CEDE|CITY|CONVERT|ASSIGN|TURN_RESET|ROLLBACK",
    "defeat": r"CONQUER|DEFEAT|CONTROL|ELIGIBILITY|OCC|CONVERT|ASSIGN|CITY|RAZED",
    "load": r"BOOT|BOUND|LOAD|INDEX|OCC|CONTROL|TILE|LEGACY|PLAYER|TURN",
}


def parse(line):
    if MARK in line:
        tail = line.split(MARK, 1)[1].strip()
        fields = dict(re.findall(r"(?:^|\s)([a-zA-Z]+)=([^\s]*)", tail))
        fields.setdefault("event", "UNPARSED")
        return fields
    if "Runtime Error" in line or "stack traceback" in line or "Error loading" in line:
        return {"event": "RUNTIME_ERROR"}
    if "[Yue_CI]" in line and any(w in line for w in ("未能", "无法", "失败", "未完成")):
        return {"event": "ORIGINAL_WARNING"}
    return None


class Check:
    def __init__(self):
        self.seq = {}
        self.starts = Counter()
        self.found = {}
        self.lines = 0

    def scan(self, fields):
        self.lines += 1
        kind = fields["event"]
        layer = fields.get("layer", "?")
        alerts = []
        if kind == "BOOT":
            self.starts[layer] += 1
            self.seq.pop(layer, None)
            self.found = {k: v for k, v in self.found.items() if k[0] != layer}
        if kind == "LOG_RESET":
            self.seq.clear()
            self.found.clear()
        if fields.get("seq", "").isdigit():
            n = int(fields["seq"])
            if layer in self.seq and n != self.seq[layer] + 1:
                alerts.append("SEQ_GAP")
            self.seq[layer] = n
        if kind == "SWAP_AFTER" and fields.get("city") == fields.get("host") and "Yue_CI_" in fields.get("type",""):
            alerts.append("SWAP_WAIT")
        if kind == "RELEASE_END" and fields.get("attached") == "true":
            src = fields.get("source")
            if (src == "-1" and fields.get("owner") != "-1") or (
                src not in ("-1",None) and fields.get("owner") != "-1" and src != fields.get("hostCenter")
            ):
                alerts.append("NO_RETURN")
        if kind == "CITY":
            key = (layer, fields.get("id"), fields.get("city"), fields.get("center"))
            if fields.get("via") == "cede" and not fields.get("saved", "").endswith("|-1"):
                alerts.append("OCC_PENDING")
            if fields.get("via") == "found-after":
                self.found[key] = fields.get("count")
            elif key in self.found and fields.get("count") != self.found[key]:
                if fields.get("colonies") not in ("", "-", None):
                    alerts.append("LAND_LATE")
                self.found.pop(key, None)
            if len(self.found) > 512:
                self.found.pop(next(iter(self.found)))
        if any(v.endswith("~cut") for v in fields.values()):
            alerts.append("TRUNCATED")
        if kind in ALERTS:
            alerts.append(kind)
        return alerts


def matches(f, alerts, a):
    if a.alerts and not alerts:
        return False
    for name in ("layer", "event"):
        arg = getattr(a, name)
        if arg and f.get(name) not in arg:
            return False
    if a.group and not re.match(CATEGORIES[a.group], f.get("event", "")):
        return False
    if a.turn is not None and f.get("t") != str(a.turn):
        return False
    if a.city is not None and str(a.city) not in [f.get(k) for k in ("city","host","capital","before","newCity")]:
        return False
    if a.plot is not None:
        keys = [f.get(k) for k in ("p","center","hostCenter","source","hostAtBuild","capCenter")]
        keys += f.get("plots","").split(",") + f.get("colonies","").split(",")
        if str(a.plot) not in keys:
            return False
    return True


def stream(path, follow, seconds):
    # 仅读取已有日志。每次最多读 256 KiB，不锁住游戏日志，不保留副本。
    if not follow:
        with path.open("rb") as fd:
            for line in fd:
                yield line.decode("utf-8","replace").rstrip()
        return
    end = time.monotonic() + seconds
    initial = True
    offset, partial, stamp, check = 0, b"", None, b""
    waiting = False
    while time.monotonic() < end:
        try:
            with path.open("rb") as fd:
                stat = os.fstat(fd.fileno())
                if initial:
                    offset = stat.st_size
                    initial = False
                fd.seek(max(offset-len(check), 0))
                if (stamp is not None and stamp != stat.st_ino) or stat.st_size < offset or fd.read(len(check)) != check:
                    yield MARK + "event=LOG_RESET"
                    offset,partial,check = 0,b"",b""
                stamp = stat.st_ino
                fd.seek(offset)
                data = fd.read(262144)
                offset = fd.tell()
                fd.seek(max(0,offset-96))
                check = fd.read(min(96,offset))
                waiting = False
            chunks = (partial+data).split(b"\n")
            partial = chunks.pop()
            if len(partial)>262144:
                yield MARK + "event=TRUNCATED"
                partial = b""
            for item in chunks:
                yield item.decode("utf-8","replace").rstrip()
            if len(data)==262144:
                continue
        except (FileNotFoundError, PermissionError) as err:
            if not waiting:
                print("等待读取日志",err, file=sys.stderr, flush=True)
            if isinstance(err,FileNotFoundError):
                initial = False
            waiting = True
        time.sleep(0.4)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--path",type=Path,default=DEFAULT)
    cli.add_argument("--follow",action="store_true",help="仅监听此后新行，遇覆盖从头读取")
    cli.add_argument("--seconds",type=int,default=1800,help="监听秒数，默认 1800，最多 14400")
    cli.add_argument("--lines",action="store_true",help="显示匹配的原始日志")
    cli.add_argument("--alerts",action="store_true",help="只显示待核实线索，含其他模组的 Lua 报错")
    cli.add_argument("--group",choices=sorted(CATEGORIES))
    cli.add_argument("--layer",action="append",choices=["GP","UI","PLOT"])
    cli.add_argument("--event",action="append")
    for key in ("turn","plot","city"):
        cli.add_argument("--"+key,type=int)
    a=cli.parse_args()
    if not 1<=a.seconds<=14400:
        cli.error("监听时间应为 1 至 14400 秒")
    check=Check()
    events,flags=Counter(),Counter()
    if a.follow:
        print("只读监听",a.path,"最长",a.seconds,"秒",flush=True)
    try:
        for n,line in enumerate(stream(a.path,a.follow,a.seconds),1):
            fields=parse(line)
            if fields is None:
                continue
            alerts=check.scan(fields)
            if not matches(fields,alerts,a):
                continue
            events[fields["event"]]+=1
            flags.update(alerts)
            if a.lines or a.alerts or a.follow:
                print(n,",".join(alerts) or "-",line,flush=True)
    except KeyboardInterrupt:
        pass
    except OSError as ex:
        cli.exit(1,str(ex)+"\n")
    print("各层启动次数",dict(check.starts),"匹配行数",sum(events.values()))
    print("事件统计",dict(events.most_common()))
    print("待核实线索",dict(flags.most_common()))
    if not check.starts and not a.follow:
        print("未见本版诊断启动标记，请在进入测试局后复查。")


if __name__=="__main__":
    main()
