"""灰白简约主题。"""

from __future__ import annotations

PALETTE = {
    "bg": "#F4F5F7",
    "surface": "#FFFFFF",
    "border": "#E5E7EB",
    "text": "#1F2328",
    "muted": "#6B7280",
    "accent": "#1F2937",
    "accent_hover": "#374151",
    "soft": "#F3F4F6",
    "selected": "#ECEFF3",
    "danger": "#B42318",
    "success": "#15803D",
}

QSS = """
* {
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", "PingFang SC", sans-serif;
    font-size: 13px;
    color: #1F2328;
}
QMainWindow, QWidget#Root { background: #F4F5F7; }
QWidget#WindowFrame { background: #F4F5F7; border: 1px solid #D7DBE0; }
QWidget#TitleBar { background: #F4F5F7; border-bottom: 1px solid #E5E7EB; }
QLabel#TitleBarTitle { font-size: 13px; font-weight: 600; color: #1F2328; }
QPushButton#WinButton, QPushButton#WinCloseButton {
    border: none; background: transparent; border-radius: 6px;
    padding: 0px; font-size: 15px; color: #4B5563;
}
QPushButton#WinButton:hover { background: #E5E7EB; color: #111827; }
QPushButton#WinButton:pressed { background: #D7DBE0; }
QPushButton#WinCloseButton:hover { background: #B42318; color: #FFFFFF; }
QPushButton#WinCloseButton:pressed { background: #8F1B13; color: #FFFFFF; }
QSizeGrip#SizeGrip { background: transparent; }
QWidget#Transparent { background: transparent; }
QWidget#ScrollBody { background: transparent; }
QToolTip { background: #1F2937; color: #FFFFFF; border: none; padding: 6px 8px; border-radius: 4px; }

/* 侧边栏 */
QWidget#Sidebar { background: #FFFFFF; border-right: 1px solid #E5E7EB; }
QLabel#Brand { font-size: 19px; font-weight: 700; color: #111827; }
QLabel#BrandSub { font-size: 11px; color: #9CA3AF; }
QLabel#Version { font-size: 11px; color: #9CA3AF; }
QPushButton#NavButton {
    text-align: left; padding: 10px 14px; border: none; border-radius: 8px;
    background: transparent; color: #4B5563; font-size: 14px;
}
QPushButton#NavButton:hover { background: #F3F4F6; }
QPushButton#NavButton:checked { background: #ECEFF3; color: #111827; font-weight: 600; }

/* 按钮 */
QPushButton {
    border: 1px solid #D7DBE0; background: #FFFFFF; border-radius: 7px;
    padding: 7px 14px; color: #1F2328;
}
QPushButton:hover { background: #F3F4F6; }
QPushButton:pressed { background: #E9ECEF; }
QPushButton:disabled { color: #9CA3AF; background: #F3F4F6; border-color: #E5E7EB; }
QPushButton#Primary {
    background: #1F2937; color: #FFFFFF; border: 1px solid #1F2937;
    font-weight: 600; padding: 8px 18px;
}
QPushButton#Primary:hover { background: #374151; border-color: #374151; }
QPushButton#Primary:pressed { background: #111827; }
QPushButton#Primary:disabled { background: #C7CCD3; border-color: #C7CCD3; color: #FFFFFF; }
QPushButton#Danger { color: #B42318; border-color: #F0D5D2; background: #FFFFFF; }
QPushButton#Danger:hover { background: #FDF2F1; }
QPushButton#Danger:disabled { color: #D9A8A3; border-color: #F3E1DF; background: #FAF7F6; }
QPushButton#Link { border: none; background: transparent; color: #4B5563; padding: 2px 4px; }
QPushButton#Link:hover { color: #111827; background: transparent; }
QPushButton#Seg {
    border: 1px solid #D7DBE0; background: #FFFFFF; color: #4B5563;
    border-radius: 7px; padding: 7px 10px;
}
QPushButton#Seg:hover { background: #F3F4F6; }
QPushButton#Seg:checked { background: #1F2937; border-color: #1F2937; color: #FFFFFF; font-weight: 600; }
QPushButton#StepButton {
    padding: 0px; font-size: 16px; font-weight: 600;
    min-width: 30px; max-width: 30px; min-height: 30px; max-height: 30px;
    border-radius: 7px;
}

/* 卡片与文字 */
QFrame#Card { background: #FFFFFF; border: 1px solid #E5E7EB; border-radius: 12px; }
QFrame#DocCard { background: #FFFFFF; border: 1px solid #E5E7EB; border-radius: 12px; }
QFrame#DocCard:hover { border-color: #9CA3AF; background: #FAFBFC; }
QFrame#SoftCard { background: #FAFAFB; border: 1px solid #E5E7EB; border-radius: 10px; }
QFrame#DropZone { background: #FAFBFC; border: 1.5px dashed #C7CED6; border-radius: 12px; }
QFrame#DropZone[active="true"] { border-color: #6B7280; background: #F3F5F7; }
QFrame#AnswerBox { background: #F7F8FA; border: 1px solid #EEF0F3; border-radius: 8px; }
QFrame#ErrorBox { background: #FDF5F4; border: 1px solid #F2D9D6; border-radius: 8px; }
QFrame#Divider { background: #EEF0F3; max-height: 1px; min-height: 1px; border: none; }
QLabel#PageTitle { font-size: 22px; font-weight: 700; color: #111827; }
QLabel#PageSubtitle { color: #6B7280; font-size: 13px; }
QLabel#SectionTitle { font-size: 15px; font-weight: 600; color: #111827; }
QLabel#Muted { color: #6B7280; font-size: 12px; }
QLabel#StatValue { font-size: 26px; font-weight: 700; color: #111827; }
QLabel#StatLabel { color: #6B7280; font-size: 12px; }
QLabel#Stem { font-size: 15px; font-weight: 600; color: #111827; }
QLabel#Option { color: #374151; font-size: 13px; }
QLabel#AnswerText { color: #111827; font-size: 14px; }
QLabel#Explanation { color: #4B5563; font-size: 13px; }
QLabel#EssenceTitle { font-size: 16px; font-weight: 600; color: #111827; }
QLabel#EssenceText { color: #374151; font-size: 16px; }
QLabel#Index { color: #9CA3AF; font-size: 12px; font-weight: 600; }
QLabel#ErrorText { color: #B42318; font-size: 12px; }
QLabel#SuccessText { color: #15803D; font-size: 12px; }
QLabel#PillType {
    background: #1F2937; color: #FFFFFF; border-radius: 9px;
    padding: 2px 9px; font-size: 11px; font-weight: 600;
}
QLabel#Pill {
    background: #F3F4F6; color: #4B5563; border-radius: 9px;
    padding: 2px 9px; font-size: 11px;
}
QLabel#PillAnswer {
    background: #E8EAED; color: #111827; border-radius: 9px;
    padding: 2px 9px; font-size: 11px; font-weight: 600;
}
QLabel#Toast {
    background: #1F2937; color: #FFFFFF; border-radius: 8px;
    padding: 10px 18px; font-size: 13px;
}
QLabel#BadgeActive {
    background: #1F2937; color: #FFFFFF; border-radius: 9px;
    padding: 2px 8px; font-size: 11px;
}
QLabel#FeedbackCorrect { color: #15803D; font-size: 14px; font-weight: 700; }
QLabel#FeedbackWrong { color: #B42318; font-size: 14px; font-weight: 700; }
QFrame#EssenceBox { background: #FAFAFB; border: 1px solid #E5E7EB; border-radius: 10px; }

/* 选项按钮：答题点击状态 */
QPushButton#OptionButton {
    text-align: left; padding: 10px 14px; border: 1px solid #D7DBE0;
    border-radius: 8px; background: #FFFFFF; color: #1F2328; font-size: 13px;
}
QPushButton#OptionButton:hover { background: #F7F8FA; }
QPushButton#OptionButton[state="selected"] {
    border: 1px solid #1F2937; background: #EEF1F4; font-weight: 600; color: #111827;
}
QPushButton#OptionButton[state="correct"] {
    border: 1px solid #15803D; background: #F1F8F3; color: #14532D; font-weight: 600;
}
QPushButton#OptionButton[state="wrong"] {
    border: 1px solid #B42318; background: #FDF4F3; color: #7A1A12; font-weight: 600;
}

/* 输入控件 */
QLineEdit, QComboBox, QSpinBox, QTextEdit, QPlainTextEdit {
    background: #FFFFFF; border: 1px solid #D7DBE0; border-radius: 7px;
    padding: 6px 10px; selection-background-color: #DCE3EA; selection-color: #111827;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QTextEdit:focus, QPlainTextEdit:focus {
    border: 1px solid #9CA3AF;
}
QLineEdit:read-only { background: #F7F8FA; color: #4B5563; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled { background: #F7F8FA; color: #9CA3AF; }
/* 扁平组合框：drop-down 不画边框与底色，箭头由 FlatComboBox 自绘，避免 Fusion 立体边框 */
QComboBox {
    padding: 6px 30px 6px 10px;
}
QComboBox::drop-down {
    subcontrol-origin: padding; subcontrol-position: top right;
    width: 28px; border: none; background: transparent;
}
QComboBox::down-arrow { image: none; width: 0px; height: 0px; }
QComboBox QLineEdit {
    border: none; background: transparent; padding: 0px 2px;
    selection-background-color: #DCE3EA; selection-color: #111827;
}
QComboBox QLineEdit:focus { border: none; }
QComboBox QAbstractItemView {
    background: #FFFFFF; border: 1px solid #E5E7EB; outline: none;
    selection-background-color: #ECEFF3; selection-color: #111827;
    padding: 4px;
}
QCheckBox { spacing: 6px; color: #4B5563; }
QCheckBox::indicator { width: 14px; height: 14px; border: 1px solid #C7CED6; border-radius: 3px; background: #FFFFFF; }
QCheckBox::indicator:checked { background: #1F2937; border-color: #1F2937; }

/* 列表 */
QListWidget { background: transparent; border: none; outline: none; }
QListWidget::item {
    background: #FFFFFF; border: 1px solid #E5E7EB; border-radius: 10px;
    padding: 10px 12px; margin-bottom: 8px; color: #1F2328;
}
QListWidget::item:hover { background: #FAFBFC; }
QListWidget::item:selected { border: 1px solid #9CA3AF; background: #F7F8FA; color: #111827; }

/* 滚动条 */
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { width: 8px; background: transparent; margin: 2px; }
QScrollBar::handle:vertical { background: #D1D5DB; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #9CA3AF; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { height: 8px; background: transparent; margin: 2px; }
QScrollBar::handle:horizontal { background: #D1D5DB; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }
"""
