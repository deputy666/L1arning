"""题目导出为 Markdown。"""

from __future__ import annotations

import re
from pathlib import Path

from .models import QuestionSet


def set_to_markdown(qset: QuestionSet) -> str:
    lines: list[str] = [
        f"# {qset.doc_name} · {qset.mode_label}",
        "",
        f"- 生成时间：{qset.created_at}",
        f"- 模型：{qset.provider_name} / {qset.model}",
        f"- 题量：{len(qset.questions)}",
        "",
    ]
    for idx, q in enumerate(qset.questions, start=1):
        head = f"## {idx}. [{q.type}]"
        if q.difficulty:
            head += f"（{q.difficulty}）"
        lines.append(head)
        lines.append("")
        lines.append(q.stem.strip())
        lines.append("")
        for opt in q.options:
            lines.append(opt)
        if q.options:
            lines.append("")
        lines.append(f"**答案**：{q.answer or '（无）'}")
        lines.append("")
        if q.explanation:
            lines.append(f"**解析**：{q.explanation}")
            lines.append("")
        meta = []
        if q.knowledge_point:
            meta.append(f"知识点：{q.knowledge_point}")
        if q.source:
            meta.append(f"来源：{q.source}")
        if meta:
            lines.append("　".join(meta))
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def export_set(qset: QuestionSet, exports_dir: Path) -> Path:
    exports_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(qset.doc_name).stem or "题目"
    safe = re.sub(r'[\\/:*?"<>|\s]+', "_", stem)[:40]
    stamp = qset.created_at.replace("-", "").replace(":", "").replace(" ", "_")
    path = exports_dir / f"{safe}_{qset.mode_label}_{stamp}_{qset.id}.md"
    path.write_text(set_to_markdown(qset), encoding="utf-8")
    return path
