from datetime import datetime
from typing import Annotated, Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, field_validator

UTC = Annotated[datetime, PlainSerializer(lambda d: d.isoformat() + "Z" if d else None, return_type=str | None)]
CardType = Literal["concept", "paper", "algorithm", "dataset", "finding", "entity", "question", "note"]
RelStatus = Literal["suggested", "approved", "rejected"]
T = TypeVar("T")


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


# ---- stacks
class StackIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    color: str = Field(default="#6366f1", pattern=r"^#[0-9a-fA-F]{6}$")

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Name must not be blank")
        return v.strip()


class StackPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")


class StackOut(ORM):
    id: int
    name: str
    description: str
    color: str
    created_at: UTC
    updated_at: UTC
    card_count: int = 0
    document_count: int = 0


# ---- cards
class CardIn(BaseModel):
    stack_id: int
    title: str = Field(min_length=1, max_length=200)
    card_type: CardType = "note"
    summary: str = Field(default="", max_length=5000)
    content: str = Field(default="", max_length=50000)
    keywords: list[str] = Field(default_factory=list, max_length=30)
    data: dict[str, Any] = Field(default_factory=dict)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Title must not be blank")
        return v


class CardPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    card_type: CardType | None = None
    summary: str | None = Field(default=None, max_length=5000)
    content: str | None = Field(default=None, max_length=50000)
    keywords: list[str] | None = Field(default=None, max_length=30)
    data: dict[str, Any] | None = None
    stack_id: int | None = None


class SourceOut(ORM):
    id: int
    document_id: int | None
    document_name: str
    page: int | None
    quote: str


class CardOut(ORM):
    id: int
    stack_id: int
    document_id: int | None
    title: str
    summary: str
    card_type: str
    keywords: list[str]
    generated_by: str
    version: int
    created_at: UTC
    updated_at: UTC
    source_count: int = 0


class RelOut(ORM):
    id: int
    source_card_id: int
    target_card_id: int
    label: str
    status: str
    origin: str
    evidence: str
    evidence_document_id: int | None
    evidence_page: int | None
    confidence: float | None
    created_at: UTC
    source_title: str = ""
    target_title: str = ""


class CardDetail(CardOut):
    content: str
    data: dict[str, Any]
    sources: list[SourceOut]
    relationships: list[RelOut]
    prev_id: int | None = None
    next_id: int | None = None
    position_in_stack: int = 0
    stack_size: int = 0


class VersionOut(ORM):
    id: int
    version: int
    change_note: str
    created_at: UTC
    snapshot: dict[str, Any]


class RelIn(BaseModel):
    source_card_id: int
    target_card_id: int
    label: str = Field(default="related to", min_length=1, max_length=80)
    evidence: str = Field(default="", max_length=1200)


class RelPatch(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=80)
    status: RelStatus | None = None
    evidence: str | None = Field(default=None, max_length=1200)


# ---- documents
class DocOut(ORM):
    id: int
    stack_id: int | None
    filename: str
    file_type: str
    size_bytes: int
    status: str
    error: str | None
    page_count: int | None
    char_count: int
    summary: str
    generated_by: str
    keywords: list[str]
    entities: list[dict[str, Any]]
    card_count: int
    created_at: UTC
    processed_at: UTC | None


class ChunkOut(ORM):
    id: int
    idx: int
    page: int | None
    text: str


# ---- assistant
class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    conversation_id: int | None = None
    stack_id: int | None = None


class MessageOut(ORM):
    id: int
    role: str
    content: str
    citations: list[dict[str, Any]]
    mode: str
    answered: bool
    created_at: UTC


class ConversationOut(ORM):
    id: int
    title: str
    created_at: UTC


# ---- actions
class ExecIn(BaseModel):
    action_key: str = Field(max_length=60)
    card_ids: list[int] = Field(min_length=1, max_length=50)
    params: dict[str, Any] = Field(default_factory=dict)


class ExecOut(ORM):
    id: int
    action_key: str
    card_ids: list[int]
    params: dict[str, Any]
    status: str
    result: dict[str, Any] | None
    error: str | None
    created_at: UTC
    approved_at: UTC | None
    finished_at: UTC | None
    duration_ms: int | None
    action_name: str = ""


class ActivityOut(ORM):
    id: int
    kind: str
    event: str
    entity_id: int | None
    message: str
    meta: dict[str, Any]
    created_at: UTC
