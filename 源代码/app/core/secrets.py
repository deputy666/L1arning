"""API Key 本地保护。

Windows 下使用系统 DPAPI（CryptProtectData）做用户级加密，密文只能被当前 Windows 用户解开；
其他平台退化为带标记的本地保存（配合 0600 文件权限），仅用于开发环境。
密钥只落盘到本机数据目录的 config.json，不写入日志、导出文件或仓库。
"""

from __future__ import annotations

import base64
import binascii
import ctypes
import sys

DPAPI_PREFIX = "dpapi:"
PLAIN_PREFIX = "plain:"
_ENTROPY_BYTES = b"ExamReview::api-key::v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x01


class SecretError(Exception):
    """API Key 加密/解密失败。"""


def protection_backend() -> str:
    return "dpapi" if sys.platform == "win32" else "plain"


if sys.platform == "win32":
    from ctypes import wintypes

    class _DataBlob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    def _crypt32():
        lib = ctypes.windll.crypt32
        lib.CryptProtectData.argtypes = [
            ctypes.POINTER(_DataBlob),
            wintypes.LPCWSTR,
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DataBlob),
        ]
        lib.CryptProtectData.restype = wintypes.BOOL
        lib.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.POINTER(_DataBlob),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(_DataBlob),
        ]
        lib.CryptUnprotectData.restype = wintypes.BOOL
        return lib

    def _blob(data: bytes) -> tuple[_DataBlob, ctypes.Array]:
        buffer = ctypes.create_string_buffer(data, len(data))
        return _DataBlob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer

    def _dpapi(data: bytes, *, encrypt: bool) -> bytes:
        crypt32 = _crypt32()
        kernel32 = ctypes.windll.kernel32
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.LocalFree.restype = ctypes.c_void_p
        blob_in, _in_buf = _blob(data)
        entropy, _entropy_buf = _blob(_ENTROPY_BYTES)
        blob_out = _DataBlob()
        if encrypt:
            ok = crypt32.CryptProtectData(
                ctypes.byref(blob_in),
                "ExamReview API Key",
                ctypes.byref(entropy),
                None,
                None,
                _CRYPTPROTECT_UI_FORBIDDEN,
                ctypes.byref(blob_out),
            )
        else:
            ok = crypt32.CryptUnprotectData(
                ctypes.byref(blob_in),
                None,
                ctypes.byref(entropy),
                None,
                None,
                _CRYPTPROTECT_UI_FORBIDDEN,
                ctypes.byref(blob_out),
            )
        if not ok:
            raise OSError(ctypes.get_last_error() or 0, "系统凭据加密调用失败")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            kernel32.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))


def protect(plaintext: str) -> str:
    """把明文 Key 转成可落盘标记串；空串返回空串。"""
    text = (plaintext or "").strip()
    if not text:
        return ""
    raw = text.encode("utf-8")
    if sys.platform == "win32":
        try:
            encrypted = _dpapi(raw, encrypt=True)
        except OSError as exc:
            raise SecretError(f"无法加密保存 API Key：{exc}") from exc
        return DPAPI_PREFIX + base64.b64encode(encrypted).decode("ascii")
    return PLAIN_PREFIX + base64.b64encode(raw).decode("ascii")


def unprotect(token: str) -> str:
    """把落盘值还原为明文 Key；损坏、跨用户或非法内容返回空串。"""
    value = token or ""
    if not value:
        return ""
    if value.startswith(DPAPI_PREFIX):
        if sys.platform != "win32":
            return ""
        try:
            encrypted = base64.b64decode(value[len(DPAPI_PREFIX) :], validate=True)
            return _dpapi(encrypted, encrypt=False).decode("utf-8")
        except (OSError, ValueError, binascii.Error):
            return ""
    if value.startswith(PLAIN_PREFIX):
        try:
            return base64.b64decode(value[len(PLAIN_PREFIX) :], validate=True).decode("utf-8")
        except (ValueError, binascii.Error):
            return ""
    # 兼容早期未加密的旧配置：原样当作明文，下次保存或启动迁移时会被加密
    return value


def is_protected(token: str) -> bool:
    value = token or ""
    return value.startswith(DPAPI_PREFIX) or value.startswith(PLAIN_PREFIX)
