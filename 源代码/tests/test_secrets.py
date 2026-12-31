import base64
import json

from app.core import secrets as secret_store
from app.core.store import Store


def test_protect_and_unprotect_roundtrip():
    plaintext = "sk-super-secret-value-123456"
    token = secret_store.protect(plaintext)
    assert token != plaintext
    assert secret_store.is_protected(token)
    assert secret_store.unprotect(token) == plaintext
    if secret_store.protection_backend() == "dpapi":
        assert token.startswith(secret_store.DPAPI_PREFIX)
    else:
        assert token.startswith(secret_store.PLAIN_PREFIX)


def test_empty_and_broken_tokens():
    assert secret_store.protect("") == ""
    assert secret_store.unprotect("") == ""
    assert secret_store.unprotect("dpapi:@@not-base64@@") == ""
    assert secret_store.unprotect("dpapi:" + base64.b64encode(b"garbage").decode()) == ""
    assert secret_store.unprotect("plain:@@not-base64@@") == ""


def test_legacy_plaintext_passthrough():
    assert secret_store.unprotect("sk-legacy-key") == "sk-legacy-key"
    assert not secret_store.is_protected("sk-legacy-key")


def test_config_file_never_contains_plaintext_key(store):
    key = "sk-secret-value-987654321"
    store.save_provider_config("deepseek", "deepseek-chat", key)
    raw = (store.root / "config.json").read_text(encoding="utf-8")
    assert key not in raw
    saved = json.loads(raw)["providers"]["deepseek"]["api_key"]
    assert secret_store.is_protected(saved)
    if secret_store.protection_backend() == "dpapi":
        assert saved.startswith(secret_store.DPAPI_PREFIX)
    assert store.active_config().api_key == key
    assert store.provider_state("deepseek")["api_key"] == key


def test_legacy_config_is_migrated_on_start(tmp_path):
    root = tmp_path / "legacy"
    root.mkdir()
    key = "sk-legacy-value-123456"
    (root / "config.json").write_text(
        json.dumps(
            {"active_provider": "deepseek", "providers": {"deepseek": {"model": "deepseek-chat", "api_key": key}}}
        ),
        encoding="utf-8",
    )
    store = Store(root)
    raw = (root / "config.json").read_text(encoding="utf-8")
    assert key not in raw
    assert store.active_config().api_key == key


def test_undecryptable_key_marks_provider_unconfigured(tmp_path):
    root = tmp_path / "broken"
    root.mkdir()
    (root / "config.json").write_text(
        json.dumps(
            {
                "active_provider": "deepseek",
                "providers": {"deepseek": {"model": "deepseek-chat", "api_key": "dpapi:AAAA"}},
            }
        ),
        encoding="utf-8",
    )
    store = Store(root)
    assert store.active_config() is None
    assert store.configured_providers() == []
