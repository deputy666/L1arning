import json

from app.core.models import Chunk, Document, Question, QuestionSet
from app.core.store import Store


def _doc(doc_id="d1"):
    return Document(
        id=doc_id,
        name="高数.md",
        source_path="D:/tmp/高数.md",
        added_at="2026-12-31 10:00",
        char_count=12,
        chunks=[Chunk(id="c001", title="极限", content="极限的定义")],
    )


def _qset(set_id="s1"):
    return QuestionSet(
        id=set_id,
        doc_id="d1",
        doc_name="高数.md",
        mode="generate",
        created_at="2026-12-31 10:01",
        provider_name="DeepSeek",
        model="deepseek-chat",
        questions=[Question(type="单选题", stem="题干", options=["A. 1", "B. 2"], answer="A", explanation="解析")],
    )


def test_config_roundtrip(store):
    assert store.active_config() is None
    store.save_provider_config("deepseek", "deepseek-chat", "sk-test")
    config = store.active_config()
    assert config is not None
    assert config.provider.id == "deepseek"
    assert config.model == "deepseek-chat"
    assert config.api_key == "sk-test"
    assert config.provider.base_url == "https://api.deepseek.com/v1"
    assert store.configured_providers() == [("deepseek", "DeepSeek", "deepseek-chat")]


def test_save_inactive_provider_keeps_active(store):
    store.save_provider_config("deepseek", "deepseek-chat", "sk-a")
    store.save_provider_config("qwen", "qwen-plus", "sk-b", make_active=False)
    active = store.active_config()
    assert active.provider.id == "deepseek"
    assert store.provider_state("qwen")["model"] == "qwen-plus"
    assert len(store.configured_providers()) == 2


def test_active_config_none_when_key_missing(store):
    store.save_provider_config("gemini", "gemini-2.5-flash", "")
    assert store.active_config() is None


def test_documents_crud(store):
    store.add_document(_doc("d1"))
    store.add_document(_doc("d2"))
    docs = store.list_documents()
    assert [d.id for d in docs] == ["d2", "d1"]  # 最新在前
    assert docs[0].chunks[0].title == "极限"
    assert store.get_document("d1").name == "高数.md"
    assert store.delete_document("d1") is True
    assert store.delete_document("d1") is False
    assert [d.id for d in store.list_documents()] == ["d2"]


def test_sets_crud(store):
    store.add_set(_qset("s1"))
    store.add_set(_qset("s2"))
    sets = store.list_sets()
    assert [s.id for s in sets] == ["s2", "s1"]
    loaded = store.get_set("s1")
    assert loaded.questions[0].stem == "题干"
    assert loaded.mode_label == "AI 出题"
    assert store.delete_set("s1") is True
    assert store.delete_set("s1") is False
    assert [s.id for s in store.list_sets()] == ["s2"]


def test_corrupted_json_falls_back(store):
    (store.root / "documents.json").write_text("{oops", encoding="utf-8")
    assert store.list_documents() == []
    (store.root / "config.json").write_text('{"active_provider": 123}', encoding="utf-8")
    store.add_document(_doc())
    assert len(store.list_documents()) == 1


def test_available_models_persist_without_touching_key(store):
    store.save_provider_config("deepseek", "deepseek-chat", "sk-test")
    store.save_provider_models("deepseek", ["deepseek-chat", "deepseek-v4-preview"])
    assert store.provider_models("deepseek") == ["deepseek-chat", "deepseek-v4-preview"]
    assert store.provider_models_synced_at("deepseek") != ""
    assert store.provider_models_synced_at("qwen") == ""
    state = store.provider_state("deepseek")
    assert state["api_key"] == "sk-test"
    assert state["model"] == "deepseek-chat"
    assert store.provider_models("openai") == []
    raw = (store.root / "config.json").read_text(encoding="utf-8")
    assert "deepseek-v4-preview" in raw
    assert "sk-test" not in raw


def test_save_models_for_unconfigured_provider(store):
    store.save_provider_models("qwen", ["qwen-plus", "qwen3-max"])
    assert store.provider_models("qwen") == ["qwen-plus", "qwen3-max"]
    assert store.active_config() is None


def test_retired_model_names_migrated_on_start(tmp_path):
    root = tmp_path / "oldconfig"
    root.mkdir()
    key = "sk-keep-123456"
    (root / "config.json").write_text(
        json.dumps(
            {
                "active_provider": "deepseek",
                "providers": {
                    "deepseek": {"model": "deepseek-chat", "api_key": key},
                    "qwen": {"model": "deepseek-reasoner", "api_key": ""},
                    "openai": {"model": "my-custom-model", "api_key": ""},
                },
            }
        ),
        encoding="utf-8",
    )
    store = Store(root)
    assert store.provider_state("deepseek")["model"] == "deepseek-flash"
    assert store.provider_state("deepseek")["api_key"] == key
    # 其他服务商的遗留/自定义字符串不受 DeepSeek 规则影响
    assert store.provider_state("qwen")["model"] == "deepseek-reasoner"
    assert store.provider_state("openai")["model"] == "my-custom-model"


def test_no_tmp_files_left(store):
    store.add_document(_doc())
    store.save_provider_config("kimi", "kimi-latest", "k")
    leftovers = [p.name for p in store.root.iterdir() if p.suffix == ".tmp"]
    assert leftovers == []
