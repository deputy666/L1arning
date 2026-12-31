"""应用图标测试：多尺寸 ICO、内嵌 PNG、标题栏接入。"""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QLabel

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.usefixtures("qapp")


def test_icon_asset_is_valid_multi_size_ico():
    data = (ROOT / "assets" / "app_icon.ico").read_bytes()
    assert data[:4] == b"\x00\x00\x01\x00"  # ICONDIR: reserved=0, type=1(icon)
    count = int.from_bytes(data[4:6], "little")
    assert count >= 5
    sizes: set[int] = set()
    for i in range(count):
        entry = data[6 + 16 * i : 6 + 16 * (i + 1)]
        width = entry[0] or 256
        length = int.from_bytes(entry[8:12], "little")
        offset = int.from_bytes(entry[12:16], "little")
        payload = data[offset : offset + length]
        assert payload[:8] == b"\x89PNG\r\n\x1a\n"  # 条目应为 PNG 数据
        assert len(payload) > 0
        sizes.add(width)
    assert {256, 128, 64, 48, 32, 16} <= sizes


def test_icon_art_embeds_decodable_png():
    from app.ui.icon_art import APP_ICON_PNG_B64, app_icon, app_icon_pixmap

    image = QImage.fromData(base64.b64decode(APP_ICON_PNG_B64), "PNG")
    assert not image.isNull()
    assert image.width() == 256 and image.height() == 256

    pixmap = app_icon_pixmap(22)
    assert not pixmap.isNull() and pixmap.width() == 22
    assert not app_icon().isNull()


def test_icon_pixels_match_design(qapp):
    """灰黑底 + 白色 L：四角为灰黑、白色主体占一定比例。"""
    from app.ui.icon_art import APP_ICON_PNG_B64

    image = QImage.fromData(base64.b64decode(APP_ICON_PNG_B64), "PNG")
    # 圆角半径约 58px，(30,30) 在圆角内，应为灰黑背景
    corner = image.pixelColor(30, 30)
    assert abs(corner.red() - 0x26) < 12 and abs(corner.green() - 0x29) < 12
    # 白色 L 应占据可见区域一定比例（按抽样统计，避免依赖具体字形坐标）
    sampled_white = sampled_dark = sampled_total = 0
    for x in range(0, 256, 4):
        for y in range(0, 256, 4):
            color = image.pixelColor(x, y)
            if color.alpha() < 200:
                continue
            sampled_total += 1
            if color.value() > 220:
                sampled_white += 1
            elif color.value() < 80:
                sampled_dark += 1
    assert sampled_total > 0
    assert sampled_white / sampled_total > 0.04  # 大写 L 有明显的白色主体
    assert sampled_dark / sampled_total > 0.50  # 背景为灰黑色主体


def test_main_window_uses_app_icon(qapp, tmp_path):
    from app.core.store import Store
    from app.ui.main_window import MainWindow

    win = MainWindow(Store(tmp_path / "data"))
    try:
        icon = win.windowIcon()
        assert not icon.isNull()
        assert len(icon.availableSizes()) > 0
    finally:
        win.close()


def test_title_bar_shows_icon_pixmap(qapp, tmp_path):
    from app.core.store import Store
    from app.ui.main_window import MainWindow

    win = MainWindow(Store(tmp_path / "data"))
    try:
        label = win._title_bar.findChild(QLabel, "AppIcon")
        assert label is not None
        assert label.text() == ""  # 不再使用文字“复”
        assert label.pixmap() is not None and not label.pixmap().isNull()
        assert label.pixmap().width() == 22
    finally:
        win.close()
