"""应用数据目录。默认写入用户目录，可用 EXAM_REVIEW_HOME 覆盖（测试用）。"""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "ExamReview"
APP_TITLE = "期末复习助手"
APP_VERSION = "0.1.0"


def data_dir() -> Path:
    env = os.environ.get("EXAM_REVIEW_HOME")
    if env:
        path = Path(env)
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
        path = base / APP_NAME
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
        path = base / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path
