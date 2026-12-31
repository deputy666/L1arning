"""内嵌应用图标（由 scripts/make_icon.py 自动生成，请勿手改）。"""

from __future__ import annotations

import base64

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QImage, QPixmap

APP_ICON_PNG_B64 = (
    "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"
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
