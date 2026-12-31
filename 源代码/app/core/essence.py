"""题目相关精华知识点：本地提取 + 严格匹配 + 缓存（不调用 API）。

匹配原则：宁可不展示教材要点，也不展示与题目/答案无关的牵强片段。
- 优先用 knowledge_point 在知识点片段中的覆盖率与精确命中定位片段；
- 只有在片段与知识点/解析有足够强关联时才截取教材要点；
- 节选围绕命中的知识点定位，而不是机械截取片段开头。
"""

from __future__ import annotations

import re

from .cache import make_essence_key
from .models import Document, Question
from .store import Store

_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_WORD_RE = re.compile(r"[a-zA-Z0-9]{2,}")
_GENERIC_TITLE_RE = re.compile(r"^(?:#{1,6}\s*)?(?:片段|知识点)?\s*\d+$")
_SENTENCE_ENDS = "。！？；!?;"
# 泛词不参与匹配，避免“公式/关系/下列”等造成误命中
_STOP_TERMS = {
    "什么", "的是", "下列", "关于", "一个", "可以", "如图", "说法", "正确", "错误",
    "选项", "答案", "解析", "本题", "题目", "资料", "知识", "知识点", "公式", "关系",
}
_FUNCTION_CHARS_RE = re.compile(r"[与的和及之其中]")


def _strip_function_chars(text: str) -> str:
    return _FUNCTION_CHARS_RE.sub("", text or "")


def _terms(text: str) -> set[str]:
    """抽取用于匹配的关键词：英文/数字词 + 中文二元切分。"""
    low = (text or "").lower()
    terms: set[str] = set(_WORD_RE.findall(low))
    for run in _CJK_RUN.findall(low):
        if len(run) <= 2:
            terms.add(run)
        else:
            terms.update(run[i : i + 2] for i in range(len(run) - 1))
    return {term for term in terms if len(term) >= 2 and term not in _STOP_TERMS}


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", "", (text or "").lower())


def _coverage(terms: set[str], text_low: str) -> float:
    if not terms:
        return 0.0
    return sum(1 for term in terms if term in text_low) / len(terms)


def _best_chunk(question: Question, doc: Document | None):
    """返回 (chunk, score)；只接受与知识点/答案解析有强关联的片段，否则返回 (None, 0)。"""
    if doc is None or not doc.chunks:
        return None, 0.0
    kp = _normalize_ws(question.knowledge_point or "")
    kp_terms = _terms(_strip_function_chars(kp))
    explanation_terms = _terms(f"{question.explanation} {question.answer}")
    stem_terms = _terms(question.stem or "")

    best = None
    best_score = 0.0
    for chunk in doc.chunks:
        content_raw = chunk.content or ""
        content_low = content_raw.lower()
        title_low = (chunk.title or "").lower()
        if not content_low.strip():
            continue
        title_compact = _normalize_ws(title_low)
        content_compact = _normalize_ws(content_low)

        score = 0.0
        expl_cov = _coverage(explanation_terms, content_low)
        matched_expl = sum(1 for term in explanation_terms if term in content_low)
        if kp:
            exact_title = kp in title_compact
            exact_content = kp in content_compact
            if exact_title:
                score += 14.0
            if exact_content:
                score += 10.0
            title_cov = _coverage(kp_terms, title_low)
            content_cov = _coverage(kp_terms, content_low)
            score += title_cov * 8.0 + content_cov * 12.0
            strong = (
                exact_title
                or exact_content
                or title_cov >= 0.6
                or content_cov >= 0.6
                or (content_cov >= 0.35 and expl_cov >= 0.4 and matched_expl >= 2)
            )
        else:
            # 没有知识点名时，用解析/答案与题干关键词共同判断
            stem_cov = _coverage(stem_terms, content_low)
            matched_stem = sum(1 for term in stem_terms if term in content_low)
            if explanation_terms:
                score += expl_cov * 10.0
                strong = (expl_cov >= 0.4 and matched_expl >= 3) or (stem_cov >= 0.5 and matched_stem >= 2)
            else:
                strong = False
            score += stem_cov * 3.0

        if explanation_terms and kp_terms:
            score += expl_cov * 8.0
        if len(content_low) <= 800:
            score += 0.5
        elif len(content_low) > 3000:
            score *= 0.9  # 超长混合片段降权，优先聚焦片段

        if strong and score > best_score:
            best = chunk
            best_score = score

    if best is None or best_score < 5.0:
        return None, 0.0
    return best, best_score


def _anchor_candidates(question: Question) -> list[str]:
    anchors: list[str] = []
    kp = (question.knowledge_point or "").strip().lower()
    if kp:
        anchors.append(kp)
    for term in sorted(_terms(kp), key=len, reverse=True):
        if term not in anchors:
            anchors.append(term)
    for term in sorted(
        _terms(f"{question.explanation} {question.stem} {question.answer}"), key=len, reverse=True
    ):
        if term not in anchors:
            anchors.append(term)
    return anchors


def _excerpt_around(content: str, anchors: list[str], limit: int = 220) -> str:
    """围绕命中的知识点截取教材原文节选；找不到锚点返回空串（不强行展示）。"""
    text = re.sub(r"\s+", " ", (content or "")).strip()
    if not text:
        return ""
    low = text.lower()
    pos = -1
    for anchor in anchors:
        if len(anchor) < 2:
            continue
        found = low.find(anchor)
        if found != -1:
            pos = found
            break
    if pos == -1:
        return ""

    # 尽量从完整句子的开头截取，避免出现半句话或上一题残留
    start = max(0, pos - 32)
    lower_bound = max(0, pos - 96)
    for idx in range(pos - 1, lower_bound - 1, -1):
        if text[idx] in _SENTENCE_ENDS:
            if pos - (idx + 1) <= 70:
                start = idx + 1
            break
    end = min(len(text), start + limit)
    piece = text[start:end].strip()
    if end < len(text):
        cut = max(piece.rfind(ch) for ch in _SENTENCE_ENDS)
        if cut >= max(40, len(piece) // 2):
            piece = piece[: cut + 1]
        else:
            piece = piece.rstrip() + "…"
    return piece.strip()


def build_essence(question: Question, doc: Document | None) -> dict:
    """构建「精华知识点」：知识点名 + 解析 + 匹配到的最佳教材片段节选。"""
    chunk, _score = _best_chunk(question, doc)
    excerpt = ""
    doc_title = ""
    if chunk is not None:
        doc_title = (chunk.title or "").strip()
        excerpt = _excerpt_around(chunk.content, _anchor_candidates(question))
        if not excerpt:
            doc_title = ""

    title = (question.knowledge_point or "").strip()
    if not title and doc_title and not _GENERIC_TITLE_RE.match(doc_title):
        title = doc_title
    if not title:
        title = "相关知识点"
    explanation = (question.explanation or "").strip()
    if not explanation and excerpt:
        explanation = excerpt
        excerpt = ""
    return {
        "title": title,
        "knowledge_point": (question.knowledge_point or "").strip(),
        "explanation": explanation,
        "excerpt": excerpt,
        "doc_title": doc_title,
        "type": question.type,
    }


def suggest_knowledge_point(question: Question, doc: Document | None) -> str:
    """题目知识点缺失时，用强匹配到的片段标题兜底；没有合适标题返回空串。"""
    chunk, _score = _best_chunk(question, doc)
    if chunk is None:
        return ""
    title = re.sub(r"^#{1,6}\s*", "", (chunk.title or "").strip()).strip()
    if not title or _GENERIC_TITLE_RE.match(title) or title.startswith("片段"):
        return ""
    return title


def prime_essence(store: Store, question: Question, doc: Document | None) -> None:
    """把某题的精华知识点预先写入缓存（不计入命中/未命中统计）。"""
    key = make_essence_key(question, doc)
    if store.cache.peek("essence", key) is None:
        store.cache.put_essence(key, build_essence(question, doc))


def get_essence(store: Store, question: Question, doc: Document | None) -> dict:
    """读取精华知识点；命中缓存直接返回，未命中时本地计算并写入缓存。"""
    key = make_essence_key(question, doc)
    cached = store.cache.get_essence_value(key)
    if cached is not None:
        return cached
    essence = build_essence(question, doc)
    store.cache.put_essence(key, essence)
    return essence
