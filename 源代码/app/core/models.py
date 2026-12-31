"""核心数据模型。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from .providers import Provider


@dataclass
class Chunk:
    id: str
    title: str
    content: str

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Chunk":
        return cls(id=data.get("id", ""), title=data.get("title", ""), content=data.get("content", ""))


@dataclass
class Document:
    id: str
    name: str
    source_path: str
    added_at: str
    char_count: int
    chunks: list[Chunk] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["chunks"] = [c.to_dict() for c in self.chunks]
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Document":
        return cls(
            id=data.get("id", ""),
            name=data.get("name", ""),
            source_path=data.get("source_path", ""),
            added_at=data.get("added_at", ""),
            char_count=int(data.get("char_count", 0)),
            chunks=[Chunk.from_dict(c) for c in data.get("chunks", [])],
        )


@dataclass
class Question:
    type: str = "简答题"
    stem: str = ""
    options: list[str] = field(default_factory=list)
    answer: str = ""
    explanation: str = ""
    knowledge_point: str = ""
    difficulty: str = ""
    source: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Question":
        return cls(
            type=data.get("type", "简答题"),
            stem=data.get("stem", ""),
            options=list(data.get("options", []) or []),
            answer=data.get("answer", ""),
            explanation=data.get("explanation", ""),
            knowledge_point=data.get("knowledge_point", ""),
            difficulty=data.get("difficulty", ""),
            source=data.get("source", ""),
        )


@dataclass
class QuestionSet:
    id: str
    doc_id: str
    doc_name: str
    mode: str  # "generate" | "find"
    created_at: str
    provider_name: str
    model: str
    questions: list[Question] = field(default_factory=list)
    from_cache: bool = False  # 仅内存标记：本次结果来自本地生成缓存

    @property
    def mode_label(self) -> str:
        if self.mode == "generate":
            return "AI 出题"
        if self.mode == "mix":
            return "混合出题"
        return "查找题目"

    def to_dict(self) -> dict:
        data = asdict(self)
        data.pop("from_cache", None)  # 仅内存标记，不写入持久化文件
        data["questions"] = [q.to_dict() for q in self.questions]
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "QuestionSet":
        return cls(
            id=data.get("id", ""),
            doc_id=data.get("doc_id", ""),
            doc_name=data.get("doc_name", ""),
            mode=data.get("mode", "generate"),
            created_at=data.get("created_at", ""),
            provider_name=data.get("provider_name", ""),
            model=data.get("model", ""),
            questions=[Question.from_dict(q) for q in data.get("questions", [])],
            from_cache=bool(data.get("from_cache", False)),
        )


@dataclass
class MistakeItem:
    id: str
    question: Question
    doc_id: str = ""
    doc_name: str = ""
    created_at: str = ""
    wrong_count: int = 1
    source: str = ""

    def to_dict(self) -> dict:
        data = asdict(self)
        data["question"] = self.question.to_dict()
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "MistakeItem":
        return cls(
            id=data.get("id", ""),
            question=Question.from_dict(data.get("question", {})),
            doc_id=data.get("doc_id", ""),
            doc_name=data.get("doc_name", ""),
            created_at=data.get("created_at", ""),
            wrong_count=int(data.get("wrong_count", 1)),
            source=data.get("source", ""),
        )


@dataclass
class ApiConfig:
    provider: Provider
    model: str
    api_key: str

    @property
    def configured(self) -> bool:
        return bool(self.api_key.strip()) and bool(self.model.strip())
