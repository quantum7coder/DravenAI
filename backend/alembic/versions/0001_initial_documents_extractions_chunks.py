"""initial_documents_extractions_chunks

Revision ID: 0001_initial
Revises: 
Create Date: 2026-11-29 00:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Dialect-adaptive UUID column type: native UUID on postgresql, CHAR(36) on others (sqlite)
    uuid_type = sa.UUID(as_uuid=True).with_variant(postgresql.UUID(as_uuid=True), "postgresql")

    # 1. documents table
    op.create_table(
        "documents",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("user_id", uuid_type, nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("stored_path", sa.String(length=1024), nullable=False),
        sa.Column("mime_type", sa.String(length=100), nullable=False),
        sa.Column("file_size", sa.BigInteger(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("uploaded", "processing", "processed", "needs_review", "failed", name="document_status_enum"),
            nullable=False,
            server_default="uploaded",
        ),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_documents_user_id", "documents", ["user_id"])
    op.create_index("ix_documents_status", "documents", ["status"])
    op.create_index("ix_documents_user_status", "documents", ["user_id", "status"])

    # 2. document_extractions table
    op.create_table(
        "document_extractions",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("document_id", uuid_type, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_type", sa.String(length=100), nullable=False, server_default="general"),
        sa.Column("extracted_json", sa.JSON(), nullable=False),
        sa.Column("overall_confidence", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("source_references", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_document_extractions_document_id", "document_extractions", ["document_id"], unique=True)
    op.create_index("ix_document_extractions_document_type", "document_extractions", ["document_type"])
    op.create_index("ix_document_extractions_needs_review", "document_extractions", ["needs_review"])
    op.create_index("ix_extractions_doc_type_review", "document_extractions", ["document_type", "needs_review"])

    # 3. document_chunks table
    op.create_table(
        "document_chunks",
        sa.Column("id", uuid_type, primary_key=True, nullable=False),
        sa.Column("document_id", uuid_type, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", uuid_type, nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("chunk_text", sa.Text(), nullable=False),
        sa.Column("page_start", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("page_end", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("token_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("extraction_version", sa.String(length=50), nullable=False, server_default="1.0.0"),
        sa.Column("search_vector", sa.Text(), nullable=True),
        sa.Column("embedding", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_document_chunks_document_id", "document_chunks", ["document_id"])
    op.create_index("ix_document_chunks_user_id", "document_chunks", ["user_id"])
    op.create_index("ix_chunks_doc_chunk_index", "document_chunks", ["document_id", "chunk_index"])
    op.create_index("ix_chunks_user_doc", "document_chunks", ["user_id", "document_id"])


def downgrade() -> None:
    op.drop_table("document_chunks")
    op.drop_table("document_extractions")
    op.drop_table("documents")
