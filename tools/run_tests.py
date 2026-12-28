"""并行运行离线测试模块。"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MODULES = sorted(path.name for path in (ROOT / "tests").glob("test_*.py") if path.is_file())


def run_module(name):
    # 每个模块使用独立进程，禁用字节码写入。
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    command = [sys.executable, "-B", "-m", "unittest", "discover",
               "-s", "tests", "-p", name, "-v"]
    try:
        result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True,
                                text=True, encoding="utf-8", errors="replace")
        return name, result.returncode, result.stdout + result.stderr
    except OSError as error:
        return name, 1, str(error)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    if not MODULES:
        print("未发现测试模块", file=sys.stderr)
        return 1
    with ThreadPoolExecutor(max_workers=min(8, len(MODULES))) as pool:
        results = list(pool.map(run_module, MODULES))
    for name, status, output in results:
        print(f"\n=== {name} · 退出码 {status} ===")
        print(output, end="" if output.endswith("\n") else "\n")
    return int(any(status != 0 for _, status, _ in results))


if __name__ == "__main__":
    raise SystemExit(main())
