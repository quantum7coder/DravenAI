from typing import Any, TYPE_CHECKING
import uuid
from sqlalchemy import Float, Boolean, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db.base import Base, GUID, TimestampMixin

if TYPE_CHECKING:
    from app.models.document import Document


# Use JSONB on PostgreSQL, JSON on other dialects like SQLite
JSONType = JSON().with_variant(JSONB, "postgresql")


class DocumentExtraction(Base, TimestampMixin):
    __tablename__ = "document_extractions"

    id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        primary_key=True,
        default=uuid.uuid4,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        GUID,
        ForeignKey("documents.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    document_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        default="general",
        index=True,
    )
    extracted_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType,
        nullable=False,
        default=dict,
    )
    overall_confidence: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=1.0,
    )
    needs_review: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        index=True,
    )
    source_references: Mapped[list[Any] | dict[str, Any]] = mapped_column(
        JSONType,
        nullable=False,
        default=list,
    )

    # Relationship to parent document
    document: Mapped["Document"] = relationship(
        "Document",
        back_populates="extraction",
    )

    __table_args__ = (
        Index("ix_extractions_doc_type_review", "document_type", "needs_review"),
    )
