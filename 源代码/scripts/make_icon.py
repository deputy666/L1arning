"""生成 L1arning 应用图标：灰黑色圆角背景 + 白色大写字母 L。

用法：
    .venv/Scripts/python.exe scripts/make_icon.py

产物：
    assets/app_icon.png       256px PNG（源图）
    assets/app_icon.ico       多尺寸 ICO（256/128/64/48/32/16，PyInstaller exe 图标）
    app/ui/icon_art.py        内嵌 base64 PNG 的图标模块（界面内使用，免去打包数据文件）
"""

from __future__ import annotations

import base64
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QFontInfo, QImage, QPainter, QPainterPath, QPen  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

ASSETS = ROOT / "assets"
ICON_ART = ROOT / "app" / "ui" / "icon_art.py"
BG = QColor("#26292E")  # 灰黑色
FG = QColor("#FFFFFF")
ICO_SIZES = (256, 128, 64, 48, 32, 16)

ICON_ART_TEMPLATE = '''"""内嵌应用图标（由 scripts/make_icon.py 自动生成，请勿手改）。"""

from __future__ import annotations

import base64

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QImage, QPixmap

APP_ICON_PNG_B64 = (
{b64_lines}
)


def _decode_image() -> QImage:
    img = QImage.fromData(base64.b64decode(APP_ICON_PNG_B64), "PNG")
    return img


def app_icon_pixmap(size: int = 64) -> QPixmap:
    """任意尺寸的应用图标（灰黑底白色 L）。"""
    img = _decode_image()
    pixmap = QPixmap.fromImage(img)
    if pixmap.width() != size:
        pixmap = pixmap.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return pixmap


def app_icon() -> QIcon:
    """多尺寸 QIcon，用于窗口/任务栏图标。"""
    img = _decode_image()
    icon = QIcon()
    for size in (256, 128, 64, 48, 32, 16):
        icon.addPixmap(QPixmap.fromImage(img.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)))
    return icon
'''


def pick_font(size: int) -> QFont:
    """优先无衬线特粗字体，退而求其次用系统黑体加粗。"""
    candidates = (
        ("Arial Black", 87),
        ("Segoe UI Black", 87),
        ("Segoe UI", 87),
        ("Microsoft YaHei UI", 87),
    )
    for family, weight in candidates:
        font = QFont(family)
        font.setPixelSize(int(size * 0.60))
        font.setWeight(QFont.Weight(weight))
        resolved = QFontInfo(font).family().lower()
        if family.split()[0].lower() in resolved:
            return font
    font = QFont()
    font.setPixelSize(int(size * 0.60))
    font.setBold(True)
    return font


def render(size: int) -> QImage:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    radius = size * 0.225
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
    painter.fillPath(path, BG)
    painter.setPen(QPen(FG))
    painter.setFont(pick_font(size))
    # 光学居中：大写字母 L 的视觉重心略高于几何中心，向上微调
    rect = QRectF(0, -size * 0.022, size, size)
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "L")
    painter.end()
    return image


def png_bytes(image: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


def write_ico(path: Path, blobs: dict[int, bytes]) -> None:
    entries = sorted(blobs.items(), key=lambda kv: -kv[0])
    blob = bytearray()
    blob += b"\x00\x00\x01\x00" + len(entries).to_bytes(2, "little")
    offset = 6 + 16 * len(entries)
    for size, data in entries:
        dim = 0 if size >= 256 else size
        blob += bytes([dim, dim, 0, 0])
        blob += (1).to_bytes(2, "little")   # planes
        blob += (32).to_bytes(2, "little")  # bpp
        blob += len(data).to_bytes(4, "little")
        blob += offset.to_bytes(4, "little")
        offset += len(data)
    for _size, data in entries:
        blob += data
    path.write_bytes(bytes(blob))


def main() -> int:
    _app = QApplication(["make_icon"])  # noqa: F841 - QImage 文本渲染需要应用实例
    ASSETS.mkdir(exist_ok=True)

    blobs: dict[int, bytes] = {}
    for size in ICO_SIZES:
        blobs[size] = png_bytes(render(size))

    write_ico(ASSETS / "app_icon.ico", blobs)
    (ASSETS / "app_icon.png").write_bytes(blobs[256])

    b64 = base64.b64encode(blobs[256]).decode("ascii")
    lines = [f'    "{b64[i : i + 76]}"' for i in range(0, len(b64), 76)]
    ICON_ART.write_text(
        ICON_ART_TEMPLATE.replace("{b64_lines}", "\n".join(lines)),
        encoding="utf-8",
    )
    print(f"图标已生成：{ASSETS / 'app_icon.ico'}、{ASSETS / 'app_icon.png'}、{ICON_ART}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
