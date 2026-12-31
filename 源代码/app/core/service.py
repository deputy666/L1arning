"""业务编排：串联配置、资料、AI 调用、本地缓存、解析与入库。"""

from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import datetime

from .ai_client import chat
from .cache import make_generation_key
from .essence import prime_essence, suggest_knowledge_point
from .models import ApiConfig, Chunk, Document, Question, QuestionSet
from .parsing import parse_questions
from .prompt import build_prompt
from .store import Store

# 每个知识点一道题时，每次调用模型处理的知识点数：避免单次输出过长被截断
PER_KNOWLEDGE_BATCH_SIZE = 8

_GENERIC_TITLE_RE = re.compile(r"^(?:片段|知识点)?\s*\d+$")
_SPLIT_RE = re.compile(r"[\s,，。；;：:、/\\|()（）\[\]【】<>《》\"'“”‘’!?！？]+")


class ServiceError(Exception):
    """业务层错误，message 直接展示给用户。"""


def require_config(store: Store) -> tuple[ApiConfig, str]:
    """读取当前生效的 API 配置，未配置时抛出带指引的 ServiceError。"""
    config = store.active_config()
    if config is None:
        raise ServiceError("尚未配置 AI 接口，请先到「设置」选择服务商、模型并填写 API Key")
    return config, f"{config.provider.name} · {config.model}"


def _compact(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", str(text or "")).lower()
    return "".join(ch for ch in normalized if ch.isalnum())


def select_knowledge_chunks(doc: Document | None, focus: str = "") -> list[Chunk]:
    """按聚焦知识点筛选要出题的知识点（片段）；留空或不匹配时覆盖整份资料。

    匹配顺序：片段标题命中 → 片段正文命中 → 回退全部片段。
    """
    if doc is None:
        return []
    chunks = list(doc.chunks)
    focus_text = (focus or "").strip()
    if not chunks or not focus_text:
        return chunks
    compact_focus = _compact(focus_text)
    if not compact_focus:
        return chunks
    tokens = [t for t in (_compact(p) for p in _SPLIT_RE.split(focus_text)) if len(t) >= 2]
    if compact_focus not in tokens and len(compact_focus) >= 2:
        tokens.append(compact_focus)

    def _title_match(chunk: Chunk) -> bool:
        title = _compact(chunk.title)
        if not title:
            return False
        if title in compact_focus and len(title) >= 2:
            return True
        return any(token in title for token in tokens)

    title_hits = [c for c in chunks if _title_match(c)]
    if title_hits:
        return title_hits

    def _content_match(chunk: Chunk) -> bool:
        content = _compact(chunk.content)
        return any(token in content for token in tokens if len(token) >= 2)

    content_hits = [c for c in chunks if _content_match(c)]
    return content_hits or chunks


def _generic_title(title: str) -> bool:
    return bool(_GENERIC_TITLE_RE.match((title or "").strip()))


def _fill_missing_knowledge_points(
    questions: list[Question],
    doc: Document,
    batch: list[Chunk] | None = None,
) -> None:
    """模型漏填知识点时兜底：优先用对应知识点标题，否则强匹配片段标题，最后给通用值。"""
    aligned = batch is not None and len(batch) == len(questions)
    for index, question in enumerate(questions):
        if (question.knowledge_point or "").strip():
            continue
        title = ""
        if aligned and batch is not None:
            candidate = (batch[index].title or "").strip()
            if candidate and not _generic_title(candidate):
                title = candidate
        if not title:
            title = suggest_knowledge_point(question, doc) or "综合知识点"
        question.knowledge_point = title


def generate_questions(
    store: Store,
    doc: Document,
    *,
    mode: str,
    focus: str = "",
    question_type: str = "混合题型",
    count: int = 5,
    difficulty: str = "不限",
    per_knowledge_point: bool = False,
) -> QuestionSet:
    config = store.active_config()
    if config is None:
        raise ServiceError("尚未配置 AI 接口，请先到「设置」选择服务商、模型并填写 API Key")
    if not doc.chunks:
        raise ServiceError("该资料没有可用的知识点内容，请重新导入")

    if per_knowledge_point:
        chunks = select_knowledge_chunks(doc, focus)
        if not chunks:
            raise ServiceError("当前资料没有可用于出题的知识点，请重新导入资料")
        effective_count = len(chunks)
    else:
        chunks = []
        effective_count = max(1, min(int(count), 20))

    # 1) 生成缓存：重复提问 / 相近问法（聚焦知识点规范化后一致）直接复用，不调用 API
    cache_key = make_generation_key(
        config,
        doc,
        mode=mode,
        focus=focus,
        question_type=question_type,
        count=effective_count,
        difficulty=difficulty,
        per_knowledge_point=per_knowledge_point,
    )
    cached_set = store.cache.get_generation(cache_key)
    if cached_set is not None:
        cached_set.from_cache = True
        if store.get_set(cached_set.id) is None:
            # 题库里被删过也允许从缓存恢复，避免重新花 Token
            store.add_set(cached_set)
        for question in cached_set.questions:
            prime_essence(store, question, doc)
        return cached_set

    # 2) 未命中：调用模型并解析
    questions: list[Question] = []
    if per_knowledge_point:
        # 按知识点分批：每个知识点只出 1 道题，批次控制在输出预算内避免截断
        for start in range(0, len(chunks), PER_KNOWLEDGE_BATCH_SIZE):
            batch = chunks[start : start + PER_KNOWLEDGE_BATCH_SIZE]
            system, user = build_prompt(
                mode=mode,
                doc_name=doc.name,
                chunks=batch,
                focus=focus,
                question_type=question_type,
                count=len(batch),
                difficulty=difficulty,
                per_knowledge_point=True,
            )
            max_tokens = min(2048 + len(batch) * 1000, 16384)
            raw = chat(config, system, user, temperature=0.4, max_tokens=max_tokens)
            batch_questions = parse_questions(raw)
            _fill_missing_knowledge_points(batch_questions, doc, batch)
            questions.extend(batch_questions)
    else:
        system, user = build_prompt(
            mode=mode,
            doc_name=doc.name,
            chunks=doc.chunks,
            focus=focus,
            question_type=question_type,
            count=effective_count,
            difficulty=difficulty,
        )
        max_tokens = min(2048 + effective_count * 1000, 16384)
        raw = chat(config, system, user, temperature=0.4, max_tokens=max_tokens)
        questions = parse_questions(raw)
        _fill_missing_knowledge_points(questions, doc)

    qset = QuestionSet(
        id=uuid.uuid4().hex[:10],
        doc_id=doc.id,
        doc_name=doc.name,
        mode=mode,
        created_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
        provider_name=config.provider.name,
        model=config.model,
        questions=questions,
    )
    store.add_set(qset)
    # 3) 写入生成缓存，并预生成每道题的精华知识点缓存（之后答题/错题重刷全部本地命中）
    store.cache.put_generation(cache_key, qset)
    for question in qset.questions:
        prime_essence(store, question, doc)
    return qset
