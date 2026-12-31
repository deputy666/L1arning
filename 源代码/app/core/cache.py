"""本地请求/结果缓存：减少重复与相近问题带来的 API Token 消耗。

三层命中来源：
1. 生成缓存：同一文档（按净化后内容指纹）+ 服务商/模型 + 模式 + 题型/数量/难度 +
   规范化后的聚焦知识点 → 直接复用已生成的题目，不再调用 API；
2. 精华知识点缓存：答题完成后展示的知识点提炼按「题目指纹 + 文档指纹」缓存；
3. 本地流程（翻页、重复作答、错题重刷）只读本地题库/缓存，天然 0 API 调用。
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import tempfile
import unicodedata
from pathlib import Path

from .models import ApiConfig, Document, Question, QuestionSet

CACHE_VERSION = "gen-v4"  # 提示词/知识点规则变更时递增，自动失效旧生成缓存
ESSENCE_VERSION = "ess-v2"
CACHE_SCHEMA_VERSION = 2
MAX_GENERATION_ENTRIES = 200
MAX_ESSENCE_ENTRIES = 600

_CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNITS = {"十": 10, "百": 100}


def _cn_numeral_to_int(text: str) -> int | None:
    text = text.strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    total = 0
    current = 0
    for ch in text:
        if ch in _CN_DIGITS:
            current = _CN_DIGITS[ch]
        elif ch in _CN_UNITS:
            unit = _CN_UNITS[ch]
            if current == 0:
                current = 1
            total += current * unit
            current = 0
        else:
            return None
    return total + current


def canonical_focus(focus: str) -> str:
    """聚焦知识点的规范化：全半角统一、小写、中文数字章节转阿拉伯数字、
    去空白与标点、章节前缀单独提取、其余词元排序。用于让「相近问法」命中同一缓存。
    """
    text = unicodedata.normalize("NFKC", str(focus or "")).lower().strip()
    if not text:
        return ""
    # 合并「第 3 章」中间的空格
    text = re.sub(r"第\s*([零〇一二两三四五六七八九十百0-9]+)\s*([章节讲课篇])", r"第\1\2", text)

    def _num_repl(match: re.Match) -> str:
        value = _cn_numeral_to_int(match.group(1))
        return f"第{value if value is not None else match.group(1)}{match.group(2)}"

    text = re.sub(r"第([零〇一二两三四五六七八九十百0-9]+)([章节讲课篇])", _num_repl, text)
    tokens = re.findall(r"[0-9a-z\u4e00-\u9fff]+", text)
    if not tokens:
        return ""
    chapter = ""
    rest: list[str] = []
    for token in tokens:
        match = re.fullmatch(r"(第\d+[章节讲课篇])(.*)", token)
        if match and not chapter:
            chapter = match.group(1)
            if match.group(2):
                rest.append(match.group(2))
        else:
            rest.append(token)
    rest_sorted = "".join(sorted(rest))
    if chapter:
        return f"{chapter}|{rest_sorted}"
    return rest_sorted


def doc_fingerprint(doc: Document | None) -> str:
    """按净化后的知识点内容计算指纹；文档内容变化会导致缓存失效。"""
    if doc is None:
        return "none"
    digest = hashlib.sha256()
    for chunk in doc.chunks:
        digest.update(chunk.title.encode("utf-8"))
        digest.update(b"\x1f")
        digest.update(chunk.content.encode("utf-8"))
        digest.update(b"\x1e")
    return digest.hexdigest()[:16]


def question_fingerprint(question: Question) -> str:
    payload = {
        "type": question.type,
        "stem": re.sub(r"\s+", "", question.stem),
        "options": question.options,
        "answer": re.sub(r"\s+", "", question.answer),
        "explanation": re.sub(r"\s+", "", question.explanation),
        "knowledge_point": question.knowledge_point,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def make_generation_key(
    config: ApiConfig,
    doc: Document,
    *,
    mode: str,
    focus: str,
    question_type: str,
    count: int,
    difficulty: str,
    per_knowledge_point: bool = False,
) -> str:
    payload = {
        "v": CACHE_VERSION,
        "provider": config.provider.id,
        "model": config.model,
        "doc": doc_fingerprint(doc),
        "mode": mode,
        "focus": canonical_focus(focus),
        "type": question_type,
        "count": int(count),
        "difficulty": difficulty or "不限",
        "per_kp": bool(per_knowledge_point),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def make_essence_key(question: Question, doc: Document | None) -> str:
    raw = f"{ESSENCE_VERSION}|{question_fingerprint(question)}|{doc_fingerprint(doc)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class AppCache:
    """JSON 持久化的 LRU 缓存，只保存题目与知识点摘要，不保存 API Key。"""

    def __init__(
        self,
        path: str | Path,
        *,
        max_generation: int = MAX_GENERATION_ENTRIES,
        max_essence: int = MAX_ESSENCE_ENTRIES,
    ) -> None:
        self.path = Path(path)
        self._limits = {"generation": max_generation, "essence": max_essence}
        self._data: dict = {"version": CACHE_SCHEMA_VERSION, "seq": 0, "generation": {}, "essence": {}}
        self.hits = 0
        self.misses = 0
        self._load()

    # ---------- 持久化 ----------
    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(data, dict):
            return
        if data.get("version") != CACHE_SCHEMA_VERSION:
            return  # 旧版本缓存（旧的提示词/匹配逻辑）整体失效，避免复用过期结果
        self._data["seq"] = int(data.get("seq", 0) or 0)
        for ns in ("generation", "essence"):
            bucket = data.get(ns)
            self._data[ns] = bucket if isinstance(bucket, dict) else {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=self.path.name, suffix=".tmp", dir=str(self.path.parent))
        try:
            self._data["version"] = CACHE_SCHEMA_VERSION
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, ensure_ascii=False, indent=1)
            try:
                os.chmod(tmp_name, 0o600)
            except OSError:
                pass
            os.replace(tmp_name, self.path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)

    # ---------- 基础操作 ----------
    def _evict(self, namespace: str) -> None:
        bucket = self._data[namespace]
        limit = self._limits[namespace]
        if len(bucket) <= limit:
            return
        ordered = sorted(bucket.items(), key=lambda kv: int(kv[1].get("at", 0)))
        for key, _entry in ordered[: len(bucket) - limit]:
            bucket.pop(key, None)

    def peek(self, namespace: str, key: str) -> dict | None:
        """不计入命中统计的只读查询。"""
        entry = self._data.get(namespace, {}).get(key)
        if entry is None:
            return None
        return copy.deepcopy(entry.get("value"))

    def get(self, namespace: str, key: str) -> dict | None:
        entry = self._data.get(namespace, {}).get(key)
        if entry is None:
            self.misses += 1
            return None
        self.hits += 1
        self._data["seq"] = int(self._data.get("seq", 0)) + 1
        entry["at"] = self._data["seq"]
        return copy.deepcopy(entry.get("value"))

    def put(self, namespace: str, key: str, value: dict) -> None:
        if namespace not in self._limits:
            raise KeyError(namespace)
        self._data["seq"] = int(self._data.get("seq", 0)) + 1
        self._data[namespace][key] = {"at": self._data["seq"], "value": copy.deepcopy(value)}
        self._evict(namespace)
        self._save()

    def put_generation(self, key: str, qset: QuestionSet) -> None:
        self.put("generation", key, qset.to_dict())

    def get_generation(self, key: str) -> QuestionSet | None:
        value = self.get("generation", key)
        return QuestionSet.from_dict(value) if isinstance(value, dict) else None

    def put_essence(self, key: str, essence: dict) -> None:
        self.put("essence", key, essence)

    def get_essence_value(self, key: str) -> dict | None:
        return self.get("essence", key)

    def clear(self, namespace: str | None = None) -> None:
        for ns in (["generation", "essence"] if namespace is None else [namespace]):
            self._data[ns] = {}
        self._save()

    # ---------- 统计 ----------
    def reset_stats(self) -> None:
        self.hits = 0
        self.misses = 0

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        return self.hits / total if total else 0.0

    def stats(self) -> dict:
        total = self.hits + self.misses
        return {
            "hits": self.hits,
            "misses": self.misses,
            "total": total,
            "hit_rate": self.hit_rate,
        }
