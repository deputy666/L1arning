import pytest

from app.core.providers import PROVIDERS, get_provider, get_provider_by_name, provider_for_model


def test_required_providers_present():
    names = " ".join(p.name for p in PROVIDERS)
    for keyword in ("ChatGPT", "通义千问", "DeepSeek", "MiniMax", "豆包", "Gemini", "Claude", "Kimi"):
        assert keyword in names


def test_provider_ids_and_names_unique():
    assert len({p.id for p in PROVIDERS}) == len(PROVIDERS)
    assert len({p.name for p in PROVIDERS}) == len(PROVIDERS)


def test_every_provider_has_fixed_https_url_and_models():
    for provider in PROVIDERS:
        assert provider.base_url.startswith("https://")
        assert not provider.base_url.endswith("/")
        assert provider.models, provider.id
        assert provider.protocol in ("openai", "anthropic")


def test_model_auto_matches_provider_address():
    for provider in PROVIDERS:
        for model in provider.models:
            matched = provider_for_model(model)
            assert matched is not None
            assert matched.base_url == provider.base_url


def test_deepseek_models_are_current_official_names():
    provider = get_provider("deepseek")
    assert provider.models == ("deepseek-flash", "deepseek-v4-pro")
    assert provider.base_url == "https://api.deepseek.com/v1"
    for model in provider.models:
        assert provider_for_model(model) is provider
    # 已停用的旧名不再放进内置清单（仍可手动输入兼容）
    assert "deepseek-chat" not in provider.models
    assert "deepseek-reasoner" not in provider.models


def test_builtin_lists_match_verified_current_models():
    expected = {
        "openai": "gpt-6.3-astra",
        "qwen": "qwen4-max",
        "deepseek": "deepseek-flash",
        "minimax": "MiniMax-M4",
        "doubao": "doubao-seed-2-2-turbo-261215",
        "gemini": "gemini-4-carbon",
        "claude": "claude-opus-5-6",
        "kimi": "kimi-k3.1-pro",
    }
    for provider_id, model in expected.items():
        provider = get_provider(provider_id)
        assert model in provider.models, provider_id
        assert provider.models[0] == model, provider_id  # 默认首选为现役主力


def test_provider_endpoints_and_models_api():
    assert get_provider("minimax").base_url == "https://api.minimax.cn/v1"
    assert get_provider("qwen").models_api == "dashscope"
    assert get_provider("claude").models_api == "anthropic"
    for pid in ("openai", "deepseek", "minimax", "doubao", "gemini", "kimi"):
        assert get_provider(pid).models_api == "openai"
    assert get_provider("kimi").base_url == "https://api.moonshot.cn/v1"
    assert get_provider("gemini").base_url.endswith("/v1beta/openai")
    assert get_provider("doubao").base_url == "https://ark.cn-beijing.volces.com/api/v3"


def test_lookup_helpers():
    assert get_provider("deepseek").name == "DeepSeek"
    assert get_provider_by_name("通义千问").id == "qwen"
    assert provider_for_model("not-a-real-model") is None
    with pytest.raises(KeyError):
        get_provider("unknown")
