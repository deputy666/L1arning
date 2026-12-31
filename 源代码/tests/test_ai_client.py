import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.core import ai_client
from app.core.ai_client import AiError, chat
from app.core.models import ApiConfig
from app.core.providers import Provider


def _header(req, name):
    for key, value in req["headers"].items():
        if key.lower() == name.lower():
            return value
    return None


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # noqa: D401
        pass

    def _respond(self):
        server = self.server
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode("utf-8") if length else ""
        server.requests.append(
            {"method": self.command, "path": self.path, "headers": dict(self.headers), "body": body}
        )
        route = server.routes.get((self.command, self.path))
        if route is None:
            status, payload = 404, {"error": {"message": "not found"}}
        else:
            status, payload = route
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = _respond
    do_POST = _respond


@pytest.fixture
def server():
    httpd = HTTPServer(("127.0.0.1", 0), _Handler)
    httpd.requests = []
    httpd.routes = {}
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()
    thread.join(timeout=2)


def _config(server, protocol="openai", base_suffix="/v1", models_api=None):
    base = f"http://127.0.0.1:{server.server_port}{base_suffix}"
    provider = Provider(
        id="mock",
        name="Mock",
        base_url=base,
        protocol=protocol,
        models=("mock-chat",),
        models_api=models_api or ("anthropic" if protocol == "anthropic" else "openai"),
    )
    return ApiConfig(provider=provider, model="mock-chat", api_key="sk-mock")


def test_openai_chat_success(server):
    server.routes[("POST", "/v1/chat/completions")] = (
        200,
        {"choices": [{"message": {"content": '[{"stem": "题目"}]'}}]},
    )
    text = chat(_config(server), "系统提示", "用户提示")
    assert text == '[{"stem": "题目"}]'
    req = server.requests[0]
    assert _header(req, "Authorization") == "Bearer sk-mock"
    body = json.loads(req["body"])
    assert body["model"] == "mock-chat"
    assert body["messages"][0]["role"] == "system"
    assert body["stream"] is False


def test_anthropic_chat_success(server):
    server.routes[("POST", "/v1/messages")] = (
        200,
        {"content": [{"type": "text", "text": "hello"}]},
    )
    text = chat(_config(server, protocol="anthropic"), "系统提示", "用户提示")
    assert text == "hello"
    req = server.requests[0]
    assert _header(req, "x-api-key") == "sk-mock"
    assert _header(req, "anthropic-version") == "2026-10-21"
    body = json.loads(req["body"])
    assert body["system"] == "系统提示"
    assert body["messages"] == [{"role": "user", "content": "用户提示"}]


@pytest.mark.parametrize(
    ("status", "expected"),
    [(401, "API Key 无效"), (429, "稍后重试"), (500, "服务端错误"), (404, "模型名不可用")],
)
def test_chat_error_mapping(server, status, expected):
    server.routes[("POST", "/v1/chat/completions")] = (status, {"error": {"message": "boom"}})
    with pytest.raises(AiError) as excinfo:
        chat(_config(server), "s", "u")
    assert expected in str(excinfo.value)


def test_chat_empty_response(server):
    server.routes[("POST", "/v1/chat/completions")] = (200, {"choices": [{"message": {"content": "  "}}]})
    with pytest.raises(AiError, match="空内容"):
        chat(_config(server), "s", "u")


def test_chat_length_limit_empty_content(server):
    server.routes[("POST", "/v1/chat/completions")] = (
        200,
        {"choices": [{"message": {"content": ""}, "finish_reason": "length"}]},
    )
    with pytest.raises(AiError, match="长度上限"):
        chat(_config(server), "s", "u")


def test_missing_key_or_model():
    provider = Provider(id="p", name="P", base_url="http://127.0.0.1:1/v1", protocol="openai", models=("m",))
    with pytest.raises(AiError, match="API Key"):
        chat(ApiConfig(provider=provider, model="m", api_key=""), "s", "u")
    with pytest.raises(AiError, match="模型"):
        chat(ApiConfig(provider=provider, model="", api_key="k"), "s", "u")


def test_connection_refused():
    provider = Provider(id="p", name="P", base_url="http://127.0.0.1:1/v1", protocol="openai", models=("m",))
    with pytest.raises(AiError, match="无法连接|超时"):
        chat(ApiConfig(provider=provider, model="m", api_key="k"), "s", "u", timeout=2)


def test_models_endpoint_connection(server):
    server.routes[("GET", "/v1/models")] = (200, {"data": [{"id": "mock-chat"}]})
    msg = ai_client.test_connection(_config(server))
    assert "连接成功" in msg and "mock-chat" in msg


def test_connection_warns_missing_model(server):
    server.routes[("GET", "/v1/models")] = (200, {"data": [{"id": "other-model"}]})
    msg = ai_client.test_connection(_config(server))
    assert "未找到" in msg


def test_connection_falls_back_to_chat_when_models_missing(server):
    server.routes[("POST", "/v1/chat/completions")] = (
        200,
        {"choices": [{"message": {"content": "pong"}}]},
    )
    msg = ai_client.test_connection(_config(server))
    assert "连接成功" in msg


def test_error_message_redacts_api_key(server):
    key = "sk-mock-super-secret-123456"
    base = _config(server)
    cfg = ApiConfig(provider=base.provider, model=base.model, api_key=key)
    server.routes[("POST", "/v1/chat/completions")] = (
        401,
        {"error": {"message": f"Incorrect API key provided: {key} (Authorization: Bearer {key})"}},
    )
    with pytest.raises(AiError) as excinfo:
        chat(cfg, "s", "u")
    message = str(excinfo.value)
    assert key not in message
    assert "***" in message


def test_connection_error_redacts_api_key(server):
    key = "sk-mock-super-secret-123456"
    base = _config(server)
    cfg = ApiConfig(provider=base.provider, model=base.model, api_key=key)
    server.routes[("GET", "/v1/models")] = (401, {"error": {"message": f"bad key {key}"}})
    with pytest.raises(AiError) as excinfo:
        ai_client.test_connection(cfg)
    assert key not in str(excinfo.value)


def test_redact_secret_patterns():
    masked = ai_client.redact_secret("失败：sk-abcdef123456 与 AIzaSyA1234567890abcdef")
    assert "sk-abcdef123456" not in masked
    assert "AIzaSyA1234567890abcdef" not in masked
    assert ai_client.redact_secret("普通错误信息") == "普通错误信息"


def test_list_models_openai_sorts_and_dedupes(server):
    server.routes[("GET", "/v1/models")] = (
        200,
        {"data": [{"id": "zeta"}, {"id": "mock-chat"}, {"id": "alpha"}, {"id": "mock-chat"}]},
    )
    models = ai_client.list_models(_config(server))
    assert models == ["mock-chat", "alpha", "zeta"]
    assert _header(server.requests[0], "Authorization") == "Bearer sk-mock"


def test_list_models_anthropic_paginates(server):
    first = "/v1/models?limit=1000&lifecycle%5B%5D=active"
    second = first + "&after_id=claude-b"
    server.routes[("GET", first)] = (
        200,
        {"data": [{"id": "claude-b"}], "has_more": True, "last_id": "claude-b"},
    )
    server.routes[("GET", second)] = (
        200,
        {"data": [{"id": "claude-a"}], "has_more": False},
    )
    models = ai_client.list_models(_config(server, protocol="anthropic"))
    assert models == ["claude-a", "claude-b"]
    assert _header(server.requests[0], "x-api-key") == "sk-mock"
    assert _header(server.requests[0], "anthropic-version") == "2026-10-21"
    assert len(server.requests) == 2


def test_list_models_dashscope_paginates_and_reads_output_models(server):
    base = f"http://127.0.0.1:{server.server_port}/compatible-mode/v1"
    provider = Provider(
        id="qwen",
        name="通义千问",
        base_url=base,
        protocol="openai",
        models=("qwen4-max",),
        models_api="dashscope",
    )
    cfg = ApiConfig(provider=provider, model="qwen4-max", api_key="sk-mock")
    server.routes[("GET", "/api/v1/models?page_no=1&page_size=100")] = (
        200,
        {
            "success": True,
            "output": {
                "total": 4,
                "models": [
                    {"model": "qwen3.8-flash"},
                    {"model": "qwen4-max"},
                    {"model": "text-embedding-v4"},
                ],
            },
        },
    )
    server.routes[("GET", "/api/v1/models?page_no=2&page_size=100")] = (
        200,
        {"success": True, "output": {"total": 4, "models": [{"model": "qwen-extra"}]}},
    )
    models = ai_client.list_models(cfg)
    assert models == ["qwen4-max", "qwen-extra", "qwen3.8-flash"]
    assert "text-embedding-v4" not in models
    assert _header(server.requests[0], "Authorization") == "Bearer sk-mock"
    assert len(server.requests) == 2


def test_list_models_gemini_strips_models_prefix(server):
    base = f"http://127.0.0.1:{server.server_port}/v1beta/openai"
    provider = Provider(
        id="gemini",
        name="Gemini",
        base_url=base,
        protocol="openai",
        models=("gemini-4-carbon", "gemini-3.8-flash"),
    )
    cfg = ApiConfig(provider=provider, model="gemini-4-carbon", api_key="sk-mock")
    server.routes[("GET", "/v1beta/openai/models")] = (
        200,
        {
            "object": "list",
            "data": [
                {"id": "models/gemini-3.8-flash"},
                {"id": "models/gemini-4-carbon"},
            ],
        },
    )
    models = ai_client.list_models(cfg)
    assert models == ["gemini-4-carbon", "gemini-3.8-flash"]
    assert all(not m.startswith("models/") for m in models)


def test_list_models_filters_non_chat_models(server):
    server.routes[("GET", "/v1/models")] = (
        200,
        {
            "data": [
                {"id": "gpt-6.3-astra"},
                {"id": "gpt-4o-mini-tts"},
                {"id": "text-embedding-3-large"},
                {"id": "whisper-1"},
                {"id": "dall-e-3"},
                {"id": "gpt-realtime"},
                {"id": "gpt-image-1"},
                {"id": "gpt-5.2-codex"},
                {"id": "gpt-6.2-sol"},
            ]
        },
    )
    models = ai_client.list_models(_config(server))
    assert models == ["gpt-6.2-sol", "gpt-6.3-astra"]


def test_list_models_filters_by_metadata_domain(server):
    base = f"http://127.0.0.1:{server.server_port}/api/v3"
    provider = Provider(
        id="doubao", name="豆包", base_url=base, protocol="openai", models=("doubao-seed-evolving",)
    )
    cfg = ApiConfig(provider=provider, model="doubao-seed-evolving", api_key="sk-mock")
    server.routes[("GET", "/api/v3/models")] = (
        200,
        {
            "data": [
                {"id": "alpha-model", "domain": "ImageGeneration"},
                {"id": "beta-model", "domain": "LLM"},
                {"id": "gamma-model", "domain": "VLM", "modalities": {"output_modalities": ["text"]}},
                {
                    "id": "delta-model",
                    "domain": "LLM",
                    "modalities": {"output_modalities": ["audio"]},
                },
            ]
        },
    )
    models = ai_client.list_models(cfg)
    assert models == ["beta-model", "gamma-model"]


def test_list_models_keeps_original_when_all_filtered(server):
    server.routes[("GET", "/v1/models")] = (
        200,
        {"data": [{"id": "text-embedding-3"}, {"id": "whisper-1"}]},
    )
    models = ai_client.list_models(_config(server))
    assert models == ["text-embedding-3", "whisper-1"]


def test_list_models_errors(server):
    base = _config(server)
    with pytest.raises(AiError, match="API Key"):
        ai_client.list_models(ApiConfig(provider=base.provider, model=base.model, api_key=""))
    server.routes[("GET", "/v1/models")] = (200, {"data": []})
    with pytest.raises(AiError, match="未返回任何模型"):
        ai_client.list_models(base)
    key = "sk-list-secret-123456"
    cfg = ApiConfig(provider=base.provider, model=base.model, api_key=key)
    server.routes[("GET", "/v1/models")] = (401, {"error": {"message": f"invalid key {key}"}})
    with pytest.raises(AiError) as excinfo:
        ai_client.list_models(cfg)
    assert key not in str(excinfo.value)
    assert "API Key 无效" in str(excinfo.value)
