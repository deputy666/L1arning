"""打包为可独立运行的 Windows 程序（PyInstaller）。

用法：
    python scripts/build.py                         # 默认 onedir，产出 dist/ExamReview/
    python scripts/build.py --onefile               # 单文件，产出 dist/ExamReview.exe
    python scripts/build.py --name L1arn --out .    # 产物为项目根目录下的 L1arn/

打包产物已包含 Python 解释器与 PySide6 运行环境，分发给他人后无需再装 Python。
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description="打包期末复习助手")
    parser.add_argument("--onefile", action="store_true", help="生成单个 exe（启动稍慢）")
    parser.add_argument("--name", default="ExamReview", help="可执行文件与输出文件夹名称")
    parser.add_argument("--out", default="dist", help="输出根目录（默认 dist；相对路径相对项目根目录）")
    args = parser.parse_args()

    work_dir = ROOT / "build" / "pyinstaller"
    dist_dir = Path(args.out)
    if not dist_dir.is_absolute():
        dist_dir = ROOT / dist_dir
    dist_dir.mkdir(parents=True, exist_ok=True)
    mode = "--onefile" if args.onefile else "--onedir"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--windowed",
        "--name",
        args.name,
        mode,
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(work_dir),
        "--paths",
        str(ROOT),
        "--exclude-module",
        "tkinter",
        "--exclude-module",
        "pytest",
        str(ROOT / "main.py"),
    ]
    icon_path = ROOT / "assets" / "app_icon.ico"
    if icon_path.exists():
        cmd += ["--icon", str(icon_path)]
    print("运行打包命令：", " ".join(cmd))
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode == 0:
        target = dist_dir / (f"{args.name}.exe" if args.onefile else args.name)
        if not args.onefile:
            # PyMuPDF 自带 layout OCR 资源与开发头文件，本程序用不到，裁剪以减小体积（约 56MB）
            internal = target / "_internal" / "pymupdf"
            for unused in ("layout", "mupdf-devel"):
                shutil.rmtree(internal / unused, ignore_errors=True)
        print(f"打包完成：{target}")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
