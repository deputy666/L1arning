"""本地存储：配置、资料库、题库（JSON 文件，写入采用原子替换）。"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

from .cache import AppCache, question_fingerprint
from .models import ApiConfig, Document, MistakeItem, Question, QuestionSet
from .paths import data_dir
from .providers import PROVIDERS, get_provider, migrate_retired_model
from . import secrets as secret_store


class Store:
    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root) if root is not None else data_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        self.exports_dir = self.root / "exports"
        self.cache = AppCache(self.root / "cache.json")
        self._migrate_plaintext_keys()
        self._migrate_retired_models()

    # ---------- 基础读写 ----------
    def _path(self, name: str) -> Path:
        return self.root / name

    def _load(self, name: str, default: dict) -> dict:
        path = self._path(name)
        if not path.exists():
            return default
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default
        return data if isinstance(data, dict) else default

    def _save(self, name: str, data: dict) -> None:
        path = self._path(name)
        fd, tmp_name = tempfile.mkstemp(prefix=path.name, suffix=".tmp", dir=str(self.root))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
            try:
                os.chmod(tmp_name, 0o600)  # 仅当前用户可读写（非 Windows 生效）
            except OSError:
                pass
            os.replace(tmp_name, path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)

    # ---------- API 配置 ----------
    def load_config(self) -> dict:
        data = self._load("config.json", {"active_provider": "", "providers": {}})
        if not isinstance(data.get("providers"), dict):
            data["providers"] = {}
        return data

    def _migrate_plaintext_keys(self) -> None:
        """把旧版明文 Key 就地加密；加密失败不阻塞启动，下次保存时再试。"""
        path = self._path("config.json")
        if not path.exists():
            return
        config = self._load("config.json", {"active_provider": "", "providers": {}})
        providers = config.get("providers")
        if not isinstance(providers, dict):
            return
        changed = False
        for state in providers.values():
            if not isinstance(state, dict):
                continue
            key = state.get("api_key") or ""
            if key and not secret_store.is_protected(key):
                try:
                    state["api_key"] = secret_store.protect(key)
                except secret_store.SecretError:
                    continue
                changed = True
        if changed:
            self._save("config.json", config)

    def _migrate_retired_models(self) -> None:
        """旧配置里已停用的模型名（如 deepseek-chat / deepseek-reasoner）自动换成现役模型。"""
        path = self._path("config.json")
        if not path.exists():
            return
        config = self._load("config.json", {"active_provider": "", "providers": {}})
        providers = config.get("providers")
        if not isinstance(providers, dict):
            return
        changed = False
        for provider_id, state in providers.items():
            if not isinstance(state, dict):
                continue
            model = str(state.get("model") or "")
            migrated = migrate_retired_model(str(provider_id), model)
            if migrated != model:
                state["model"] = migrated
                changed = True
        if changed:
            self._save("config.json", config)

    def provider_state(self, provider_id: str) -> dict:
        """返回服务商状态，api_key 为解密后的明文，仅用于本进程内调用。"""
        state = self.load_config().get("providers", {}).get(provider_id, {})
        if not isinstance(state, dict):
            return {}
        result = dict(state)
        result["api_key"] = secret_store.unprotect(str(result.get("api_key") or ""))
        return result

    def save_provider_config(self, provider_id: str, model: str, api_key: str, make_active: bool = True) -> None:
        get_provider(provider_id)  # 校验 id
        config = self.load_config()
        providers = config.setdefault("providers", {})
        # 落盘的始终是加密/编码后的标记串，明文 Key 不进入 config.json
        providers[provider_id] = {"model": model, "api_key": secret_store.protect(api_key)}
        if make_active:
            config["active_provider"] = provider_id
        self._save("config.json", config)

    def active_config(self) -> ApiConfig | None:
        config = self.load_config()
        provider_id = config.get("active_provider") or ""
        if not provider_id:
            return None
        try:
            provider = get_provider(provider_id)
        except KeyError:
            return None
        state = self.provider_state(provider_id)
        model = state.get("model") or (provider.models[0] if provider.models else "")
        api_key = state.get("api_key") or ""
        cfg = ApiConfig(provider=provider, model=model, api_key=api_key)
        return cfg if cfg.configured else None

    def save_provider_models(self, provider_id: str, models: list[str]) -> None:
        """保存动态拉取到的模型 ID 列表（不含密钥），供下次打开时使用。"""
        get_provider(provider_id)
        config = self.load_config()
        providers = config.setdefault("providers", {})
        state = providers.get(provider_id)
        if not isinstance(state, dict):
            state = {}
            providers[provider_id] = state
        state["available_models"] = [str(m) for m in models if str(m).strip()]
        state["models_synced_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        self._save("config.json", config)

    def provider_models(self, provider_id: str) -> list[str]:
        """上次动态拉取并保存的模型列表；没有则返回空列表。"""
        state = self.load_config().get("providers", {}).get(provider_id, {})
        if not isinstance(state, dict):
            return []
        models = state.get("available_models")
        if not isinstance(models, list):
            return []
        return [str(m) for m in models if str(m).strip()]

    def provider_models_synced_at(self, provider_id: str) -> str:
        state = self.load_config().get("providers", {}).get(provider_id, {})
        if not isinstance(state, dict):
            return ""
        return str(state.get("models_synced_at") or "")

    def configured_providers(self) -> list[tuple[str, str, str]]:
        """返回 (provider_id, provider_name, model) 列表，仅包含已填 Key 的服务商。"""
        config = self.load_config()
        result = []
        for provider in PROVIDERS:
            state = config.get("providers", {}).get(provider.id, {})
            if not isinstance(state, dict):
                continue
            if secret_store.unprotect(str(state.get("api_key") or "")):
                result.append((provider.id, provider.name, state.get("model", "")))
        return result

    # ---------- 资料库 ----------
    def list_documents(self) -> list[Document]:
        data = self._load("documents.json", {"documents": []})
        docs = [Document.from_dict(d) for d in data.get("documents", []) if isinstance(d, dict)]
        return list(reversed(docs))

    def get_document(self, doc_id: str) -> Document | None:
        for doc in self.list_documents():
            if doc.id == doc_id:
                return doc
        return None

    def add_document(self, doc: Document) -> Document:
        data = self._load("documents.json", {"documents": []})
        documents = data.setdefault("documents", [])
        documents.append(doc.to_dict())
        self._save("documents.json", data)
        return doc

    def delete_document(self, doc_id: str) -> bool:
        data = self._load("documents.json", {"documents": []})
        before = data.get("documents", [])
        after = [d for d in before if d.get("id") != doc_id]
        if len(after) == len(before):
            return False
        data["documents"] = after
        self._save("documents.json", data)
        return True

    # ---------- 题库 ----------
    def list_sets(self) -> list[QuestionSet]:
        data = self._load("questions.json", {"sets": []})
        sets = [QuestionSet.from_dict(s) for s in data.get("sets", []) if isinstance(s, dict)]
        return list(reversed(sets))

    def get_set(self, set_id: str) -> QuestionSet | None:
        for qset in self.list_sets():
            if qset.id == set_id:
                return qset
        return None

    def add_set(self, qset: QuestionSet) -> QuestionSet:
        data = self._load("questions.json", {"sets": []})
        sets = data.setdefault("sets", [])
        sets.append(qset.to_dict())
        self._save("questions.json", data)
        return qset

    def delete_set(self, set_id: str) -> bool:
        data = self._load("questions.json", {"sets": []})
        before = data.get("sets", [])
        after = [s for s in before if s.get("id") != set_id]
        if len(after) == len(before):
            return False
        data["sets"] = after
        self._save("questions.json", data)
        return True

    # ---------- 错题本 ----------
    def list_mistakes(self) -> list[MistakeItem]:
        data = self._load("mistakes.json", {"items": []})
        items = [MistakeItem.from_dict(item) for item in data.get("items", []) if isinstance(item, dict)]
        return list(reversed(items))

    def get_mistake(self, mistake_id: str) -> MistakeItem | None:
        for item in self.list_mistakes():
            if item.id == mistake_id:
                return item
        return None

    def add_mistake(
        self,
        question: Question,
        *,
        doc_id: str = "",
        doc_name: str = "",
        source: str = "",
    ) -> tuple[MistakeItem, bool]:
        """加入错题本；同一道题（按内容指纹）只保留一条，重复加入累计错误次数。"""
        data = self._load("mistakes.json", {"items": []})
        items = data.setdefault("items", [])
        fingerprint = question_fingerprint(question)
        for raw in items:
            if isinstance(raw, dict) and raw.get("id") == fingerprint:
                existing = MistakeItem.from_dict(raw)
                existing.wrong_count += 1
                if doc_name:
                    existing.doc_name = doc_name
                if doc_id:
                    existing.doc_id = doc_id
                raw["wrong_count"] = existing.wrong_count
                raw["doc_name"] = existing.doc_name
                raw["doc_id"] = existing.doc_id
                self._save("mistakes.json", data)
                return existing, False
        item = MistakeItem(
            id=fingerprint,
            question=question,
            doc_id=doc_id,
            doc_name=doc_name,
            created_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
            wrong_count=1,
            source=source,
        )
        items.append(item.to_dict())
        self._save("mistakes.json", data)
        return item, True

    def remove_mistake(self, mistake_id: str) -> bool:
        data = self._load("mistakes.json", {"items": []})
        before = data.get("items", [])
        after = [m for m in before if m.get("id") != mistake_id]
        if len(after) == len(before):
            return False
        data["items"] = after
        self._save("mistakes.json", data)
        return True
