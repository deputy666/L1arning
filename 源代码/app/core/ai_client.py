"""AI API 调用：OpenAI 兼容协议与 Anthropic 协议，仅依赖标准库。"""

from __future__ import annotations

import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request

from .models import ApiConfig

USER_AGENT = "ExamReview/0.1"
ANTHROPIC_VERSION = "2026-10-21"

_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_\-]{6,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{10,}"),
)


def redact_secret(text: str, secret: str = "") -> str:
    """把错误信息里可能回显的凭据替换成 ***，避免 Key 进入界面提示或日志。"""
    result = str(text)
    if secret and secret.strip():
        result = result.replace(secret.strip(), "***")
    for pattern in _SECRET_PATTERNS:
        result = pattern.sub("***", result)
    return result


class AiError(Exception):
    """AI 调用失败，message 面向用户。"""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _endpoint(base_url: str, path: str) -> str:
    return base_url.rstrip("/") + "/" + path.lstrip("/")


def _http_json(
    url: str,
    *,
    payload: dict | None = None,
    headers: dict[str, str] | None = None,
    method: str | None = None,
    timeout: float = 90,
) -> dict:
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method or ("POST" if data else "GET"))
    req.add_header("User-Agent", USER_AGENT)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
        raise AiError(_friendly_http_error(exc.code, detail), status=exc.code) from exc
    except (socket.timeout, TimeoutError) as exc:
        raise AiError("请求超时，请检查网络或缩短资料后重试") from exc
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, (socket.timeout, TimeoutError)):
            raise AiError("请求超时，请检查网络后重试") from exc
        raise AiError(f"无法连接到接口地址，请检查网络：{reason}") from exc
    except ValueError as exc:
        raise AiError("接口地址格式不正确") from exc
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise AiError(f"接口返回的不是合法 JSON：{body[:120]}") from exc


def _friendly_http_error(code: int, detail: str) -> str:
    message = ""
    try:
        parsed = json.loads(detail)
        if isinstance(parsed, dict):
            err = parsed.get("error", parsed)
            if isinstance(err, dict):
                message = str(err.get("message") or err.get("code") or "")
            elif isinstance(err, str):
                message = err
    except json.JSONDecodeError:
        message = detail.strip()[:160]
    if code in (401, 403):
        base = "API Key 无效或没有访问权限"
    elif code == 402:
        base = "账户余额不足"
    elif code == 404:
        base = "接口地址或模型名不可用"
    elif code == 429:
        base = "请求过于频繁或额度不足，请稍后重试"
    elif code >= 500:
        base = f"服务端错误（{code}），请稍后重试"
    else:
        base = f"请求失败（{code}）"
    if message:
        return f"{base}：{message[:160]}"
    return base


def _openai_headers(config: ApiConfig) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {config.api_key.strip()}"}
    if "generativelanguage.googleapis.com" in config.provider.base_url:
        headers["x-goog-api-key"] = config.api_key.strip()
    return headers


def _chat_openai(config: ApiConfig, system: str, user: str, temperature: float, max_tokens: int, timeout: float) -> str:
    payload = {
        "model": config.model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    data = _http_json(
        _endpoint(config.provider.base_url, "chat/completions"),
        payload=payload,
        headers=_openai_headers(config),
        timeout=timeout,
    )
    try:
        choice = data["choices"][0]
        content = choice["message"]["content"]
        finish_reason = choice.get("finish_reason")
    except (KeyError, IndexError, TypeError) as exc:
        raise AiError("接口返回格式异常，未找到模型回答内容") from exc
    if isinstance(content, list):  # 少数兼容接口返回分段内容
        content = "".join(str(part.get("text", "")) for part in content if isinstance(part, dict))
    text = str(content or "").strip()
    if not text:
        if finish_reason == "length":
            raise AiError("模型输出达到长度上限，未能返回题目；请减少题目数量后重试")
        raise AiError("模型返回了空内容，请重试")
    return text


def _chat_anthropic(config: ApiConfig, system: str, user: str, temperature: float, max_tokens: int, timeout: float) -> str:
    payload = {
        "model": config.model,
        "max_tokens": max_tokens,
        "temperature": min(max(temperature, 0.0), 1.0),
        "system": system,
        "messages": [{"role": "user", "content": user}],
    }
    headers = {
        "x-api-key": config.api_key.strip(),
        "anthropic-version": ANTHROPIC_VERSION,
    }
    data = _http_json(
        _endpoint(config.provider.base_url, "messages"),
        payload=payload,
        headers=headers,
        timeout=timeout,
    )
    blocks = data.get("content") or []
    text = "".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip()
    if not text:
        if data.get("stop_reason") == "max_tokens":
            raise AiError("模型输出达到长度上限，未能返回题目；请减少题目数量后重试")
        raise AiError("模型返回了空内容，请重试")
    return text


def chat(
    config: ApiConfig,
    system: str,
    user: str,
    *,
    temperature: float = 0.3,
    max_tokens: int = 4096,
    timeout: float = 90,
) -> str:
    if not config.provider:
        raise AiError("未配置服务商")
    if not config.api_key.strip():
        raise AiError("请先在「设置」中填写 API Key")
    if not config.model.strip():
        raise AiError("请先在「设置」中选择模型")
    if config.provider.protocol == "anthropic":
        try:
            return _chat_anthropic(config, system, user, temperature, max_tokens, timeout)
        except AiError as exc:
            raise AiError(redact_secret(str(exc), config.api_key), status=exc.status) from None
    try:
        return _chat_openai(config, system, user, temperature, max_tokens, timeout)
    except AiError as exc:
        raise AiError(redact_secret(str(exc), config.api_key), status=exc.status) from None


def test_connection(config: ApiConfig, timeout: float = 20) -> str:
    """轻量连通性检查，成功返回提示文本，失败抛 AiError（错误信息已脱敏）。"""
    try:
        return _test_connection(config, timeout)
    except AiError as exc:
        raise AiError(redact_secret(str(exc), config.api_key), status=exc.status) from None


def _test_connection(config: ApiConfig, timeout: float = 20) -> str:
    if not config.api_key.strip():
        raise AiError("请先填写 API Key")
    base = config.provider.base_url
    if config.provider.protocol == "anthropic":
        data = _http_json(
            _endpoint(base, "models"),
            headers={"x-api-key": config.api_key.strip(), "anthropic-version": ANTHROPIC_VERSION},
            timeout=timeout,
        )
    else:
        try:
            data = _http_json(
                _endpoint(base, "models"),
                headers=_openai_headers(config),
                timeout=timeout,
            )
        except AiError as exc:
            # 个别兼容接口不提供 /models，退化为最小对话请求
            if exc.status not in (404, 405):
                raise
            chat(config, "You are a helpful assistant.", "ping", max_tokens=8, timeout=timeout)
            return f"连接成功：模型 {config.model} 可用"
    ids = [str(item.get("id", "")) for item in (data.get("data") or []) if isinstance(item, dict)]
    if ids and config.model not in ids:
        return f"连接成功，但模型列表中未找到 {config.model}，请确认模型名是否可用"
    return f"连接成功：模型 {config.model} 可用"


# 非对话模型识别：按名称词元/片段 + 部分厂商返回的领域/输出模态元数据过滤
_NON_CHAT_TOKENS = frozenset(
    {
        "embed", "embedding", "embeddings", "tts", "asr", "whisper", "transcribe", "transcription",
        "speech", "audio", "realtime", "live", "image", "images", "imagen", "banana", "video",
        "veo", "sora", "seedream", "seedance", "music", "moderation", "rerank", "character",
        "translation", "ocr", "voice", "cosyvoice", "sambert", "paraformer", "sensevoice",
        "codex", "t2v", "i2v", "wan", "wanx", "wan2", "kling", "pixverse", "vidu", "tripo",
    }
)
_NON_CHAT_SUBSTRINGS = ("dall-e", "dall·e", "dalle", "computer-use", "gpt-image", "gpt-realtime", "gpt-audio")
_NON_CHAT_DOMAINS = frozenset(
    {"ImageGeneration", "VideoGeneration", "3DGeneration", "Audio", "Embedding", "TTS", "ASR"}
)


def _extract_model_entries(data: dict) -> list[tuple[str, dict | None]]:
    """兼容多种模型列表结构：OpenAI 风格 data[]、DashScope output.models[]、models[]。"""
    if not isinstance(data, dict):
        return []
    items = data.get("data")
    if not isinstance(items, list):
        output = data.get("output")
        items = output.get("models") if isinstance(output, dict) else None
    if not isinstance(items, list):
        items = data.get("models")
    if not isinstance(items, list):
        return []
    entries: list[tuple[str, dict | None]] = []
    for item in items:
        meta: dict | None = None
        if isinstance(item, dict):
            mid = item.get("id") or item.get("model") or item.get("name")
            meta = item
        elif isinstance(item, str):
            mid = item
        else:
            mid = None
        if not mid:
            continue
        text = str(mid).strip()
        # Gemini 兼容层可能返回 "models/gemini-xxx"，调用时只需要模型 ID 本身
        if text.startswith("models/") and len(text) > len("models/"):
            text = text[len("models/") :]
        if text:
            entries.append((text, meta))
    return entries


def _extract_model_ids(data: dict) -> list[str]:
    return [mid for mid, _meta in _extract_model_entries(data)]


def _is_non_chat_model(model_id: str, meta: dict | None) -> bool:
    low = model_id.lower()
    if any(sub in low for sub in _NON_CHAT_SUBSTRINGS):
        return True
    tokens = {tok for tok in re.split(r"[^a-z0-9]+", low) if tok}
    if tokens & _NON_CHAT_TOKENS:
        return True
    if isinstance(meta, dict):
        domain = str(meta.get("domain") or "")
        if domain in _NON_CHAT_DOMAINS:
            return True
        modalities = meta.get("modalities")
        if isinstance(modalities, dict):
            outputs = modalities.get("output_modalities")
            if isinstance(outputs, list) and outputs and "text" not in {str(x).lower() for x in outputs}:
                return True
    return False


def _filter_chat_entries(entries: list[tuple[str, dict | None]]) -> list[str]:
    kept = [mid for mid, meta in entries if not _is_non_chat_model(mid, meta)]
    if kept:
        return kept
    # 防御：若全部被误过滤，则回退保留原列表，避免下拉被清空
    return [mid for mid, _meta in entries]


def _sort_model_ids(ids: list[str], preferred: tuple[str, ...]) -> list[str]:
    """内置清单里的模型按原顺序靠前，其余按名称升序。"""
    order = {model: idx for idx, model in enumerate(preferred)}
    unique = sorted({mid for mid in ids if mid})
    return sorted(unique, key=lambda mid: (0, order[mid]) if mid in order else (1, mid.lower()))


def _fetch_anthropic_models(config: ApiConfig, timeout: float) -> list[str]:
    """Anthropic: GET /v1/models?limit=1000&lifecycle[]=active，按 last_id/after_id 翻页。"""
    headers = {"x-api-key": config.api_key.strip(), "anthropic-version": ANTHROPIC_VERSION}
    entries: list[tuple[str, dict | None]] = []
    after_id = ""
    for _page in range(20):
        params: list[tuple[str, str]] = [("limit", "1000"), ("lifecycle[]", "active")]
        if after_id:
            params.append(("after_id", after_id))
        url = _endpoint(config.provider.base_url, "models") + "?" + urllib.parse.urlencode(params)
        data = _http_json(url, headers=headers, timeout=timeout)
        entries.extend(_extract_model_entries(data))
        if not data.get("has_more") or not data.get("last_id"):
            break
        after_id = str(data.get("last_id"))
    return _sort_model_ids(_filter_chat_entries(entries), config.provider.models)


def _fetch_dashscope_models(config: ApiConfig, timeout: float) -> list[str]:
    """阿里云百炼 / DashScope: GET /api/v1/models?page_no=&page_size=100，按 output.total 翻页。"""
    parts = urllib.parse.urlsplit(config.provider.base_url)
    base = f"{parts.scheme}://{parts.netloc}/api/v1/models"
    headers = _openai_headers(config)
    entries: list[tuple[str, dict | None]] = []
    page_size = 100
    for page_no in range(1, 51):
        query = urllib.parse.urlencode({"page_no": page_no, "page_size": page_size})
        data = _http_json(f"{base}?{query}", headers=headers, timeout=timeout)
        page_entries = _extract_model_entries(data)
        if not page_entries:
            break
        entries.extend(page_entries)
        output = data.get("output")
        total = output.get("total") if isinstance(output, dict) else None
        if isinstance(total, int) and total >= 0:
            if len(entries) >= total:
                break
        elif len(page_entries) < page_size:
            break
    return _sort_model_ids(_filter_chat_entries(entries), config.provider.models)


def _fetch_openai_models(config: ApiConfig, timeout: float) -> list[str]:
    data = _http_json(_endpoint(config.provider.base_url, "models"), headers=_openai_headers(config), timeout=timeout)
    entries = _extract_model_entries(data)
    return _sort_model_ids(_filter_chat_entries(entries), config.provider.models)


def _fetch_model_ids(config: ApiConfig, timeout: float) -> list[str]:
    api = config.provider.models_api
    if api == "anthropic":
        return _fetch_anthropic_models(config, timeout)
    if api == "dashscope":
        return _fetch_dashscope_models(config, timeout)
    return _fetch_openai_models(config, timeout)


def list_models(config: ApiConfig, timeout: float = 20) -> list[str]:
    """拉取该服务商当前账号可用的模型 ID 列表（错误信息已脱敏）。"""
    if not config.api_key.strip():
        raise AiError("请先填写 API Key")
    try:
        ids = _fetch_model_ids(config, timeout)
    except AiError as exc:
        raise AiError(redact_secret(str(exc), config.api_key), status=exc.status) from None
    if not ids:
        raise AiError("接口未返回任何模型，已保留原有模型清单")
    return ids
