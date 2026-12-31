"""固定服务商注册表。

服务商名称与 API 地址固定；内置模型清单按各家官方文档核对（2026-12 口径），
实际可用模型以设置页「获取模型列表」实时拉取或手动输入为准。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    base_url: str
    protocol: str  # 对话协议："openai"（Chat Completions 兼容）| "anthropic"（Messages）
    models: tuple[str, ...]
    key_hint: str = ""
    models_api: str = "openai"  # 模型列表接口类型："openai" | "anthropic" | "dashscope"


PROVIDERS: tuple[Provider, ...] = (
    Provider(
        id="openai",
        name="ChatGPT (OpenAI)",
        base_url="https://api.openai.com/v1",
        protocol="openai",
        # 2026-12 在售主线：GPT-6.3 Astra / 6.2 Astra / 6.2 Sol / 6.1 Terra / 6 Luna
        models=("gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna"),
    ),
    Provider(
        id="qwen",
        name="通义千问",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        protocol="openai",
        # 兼容模式调用仍可用（共享域名已冻结，存量服务正常）；模型列表走 DashScope 原生 /api/v1/models
        models=("qwen4-max", "qwen3.8-max", "qwen3.7-max", "qwen3.7-plus", "qwen3.8-flash"),
        models_api="dashscope",
    ),
    Provider(
        id="deepseek",
        name="DeepSeek",
        base_url="https://api.deepseek.com/v1",
        protocol="openai",
        # deepseek-flash 对应 DeepSeek-V4.1-Flash-1214，deepseek-v4-pro 对应 DeepSeek-V4-Pro-0813；
        # deepseek-chat / deepseek-reasoner 已于 2026-07-24 停用。
        models=("deepseek-flash", "deepseek-v4-pro"),
    ),
    Provider(
        id="minimax",
        name="MiniMax",
        base_url="https://api.minimax.cn/v1",
        protocol="openai",
        # 2026-11-18 起 M2/M2.5/M2.7 系列已下线
        models=("MiniMax-M4", "MiniMax-M4-Highspeed", "MiniMax-M3.1-Flash", "MiniMax-M3"),
    ),
    Provider(
        id="doubao",
        name="豆包 (火山方舟)",
        base_url="https://ark.cn-beijing.volces.com/api/v3",
        protocol="openai",
        # 方舟可用 Model ID 直接调用，也可手动输入自建推理接入点 ID（ep- 开头）
        models=(
            "doubao-seed-2-2-turbo-261215",
            "doubao-seed-evolving",
            "doubao-seed-2-1-pro-260915",
            "doubao-seed-2-1-lite-260915",
        ),
    ),
    Provider(
        id="gemini",
        name="Gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        protocol="openai",
        # Gemini 2.5 系列已于 2026-12-01 停止；当前主力为 Gemini 4 系列与 3.8 Flash
        models=(
            "gemini-4-carbon",
            "gemini-4-neon",
            "gemini-4-hydrogen",
            "gemini-helium",
            "gemini-3.8-flash",
            "gemini-3.1-pro-preview",
        ),
        key_hint="新版 Gemini 控制台生成的 API Key",
    ),
    Provider(
        id="claude",
        name="Claude (Anthropic)",
        base_url="https://api.anthropic.com/v1",
        protocol="anthropic",
        # 2026-12 官方在售：Fable 5.2 / Opus 5.6 / Sonnet 5.6 / Haiku 5.5
        models=("claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5", "claude-fable-5-2"),
        models_api="anthropic",
    ),
    Provider(
        id="kimi",
        name="Kimi (月之暗面)",
        base_url="https://api.moonshot.cn/v1",
        protocol="openai",
        # moonshot-v1 全系与 kimi-latest 已下线；在售为 K3.1 Pro / K3.1 Pro 高速版 / K3 / K3.2 Flash
        models=("kimi-k3.1-pro", "kimi-k3.1-pro-highspeed", "kimi-k3", "kimi-k3.2-flash"),
    ),
)

_BY_ID = {p.id: p for p in PROVIDERS}
_BY_MODEL = {m: p for p in PROVIDERS for m in p.models}

# 已停用但仍可能留在旧配置里的模型名 → 现役模型名（仅做兼容迁移，不再放进下拉清单）
RETIRED_MODEL_ALIASES: dict[str, dict[str, str]] = {
    "deepseek": {"deepseek-chat": "deepseek-flash", "deepseek-reasoner": "deepseek-flash"},
    # Kimi 旧版通用别名已下线，迁移到当前旗舰
    "kimi": {
        "kimi-latest": "kimi-k3.1-pro",
        "kimi-k2-0905-preview": "kimi-k3.1-pro",
        "moonshot-v1-8k": "kimi-k3.1-pro",
        "moonshot-v1-32k": "kimi-k3.1-pro",
    },
}


def migrate_retired_model(provider_id: str, model: str) -> str:
    """把旧配置里已停用的模型名映射为现役模型名；非旧名原样返回。"""
    return RETIRED_MODEL_ALIASES.get(provider_id, {}).get(model, model)


def get_provider(provider_id: str) -> Provider:
    try:
        return _BY_ID[provider_id]
    except KeyError as exc:
        raise KeyError(f"未知服务商：{provider_id}") from exc


def get_provider_by_name(name: str) -> Provider:
    for p in PROVIDERS:
        if p.name == name:
            return p
    raise KeyError(f"未知服务商：{name}")


def provider_for_model(model: str) -> Provider | None:
    """按模型名反查服务商，用于地址自动匹配。"""
    return _BY_MODEL.get(model)
