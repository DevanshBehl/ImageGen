import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def upgrade():
    text, integer = sa.String, sa.Integer
    op.create_table(
        "conversations",
        sa.Column("id", text(), primary_key=True),
        sa.Column("title", text(), nullable=False),
        sa.Column("active_image_id", text()),
        sa.Column("created_at", integer(), nullable=False),
        sa.Column("updated_at", integer(), nullable=False),
    )
    op.create_index("ix_conversations_updated_at", "conversations", ["updated_at"])
    op.create_table(
        "images",
        sa.Column("id", text(), primary_key=True),
        sa.Column("conversation_id", text(),
                  sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("parent_id", text(), sa.ForeignKey("images.id")),
        sa.Column("job_id", text(), sa.ForeignKey("jobs.id"), unique=True),
        sa.Column("kind", text(), nullable=False),
        sa.Column("original_name", text()),
        sa.Column("format", text(), nullable=False),
        sa.Column("width", integer(), nullable=False),
        sa.Column("height", integer(), nullable=False),
        sa.Column("bytes", integer(), nullable=False),
        sa.Column("created_at", integer(), nullable=False),
        sa.Column("deleted_at", integer()),
    )
    op.create_index("ix_images_conversation_id", "images", ["conversation_id"])
    op.create_table(
        "jobs",
        sa.Column("id", text(), primary_key=True),
        sa.Column("conversation_id", text(),
                  sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_image_id", text(), sa.ForeignKey("images.id"), nullable=False),
        sa.Column("retry_of", text(), sa.ForeignKey("jobs.id")),
        sa.Column("client_key", text(), nullable=False, unique=True),
        sa.Column("prompt", text(), nullable=False),
        sa.Column("engine_prompt", text(), nullable=False),
        sa.Column("preservation", text(), nullable=False),
        sa.Column("profile", text(), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("seed", integer(), nullable=False),
        sa.Column("status", text(), nullable=False),
        sa.Column("position", integer(), nullable=False),
        sa.Column("stage", text()),
        sa.Column("step", integer()),
        sa.Column("total_steps", integer()),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("error", text()),
        sa.Column("created_at", integer(), nullable=False),
        sa.Column("started_at", integer()),
        sa.Column("finished_at", integer()),
    )
    op.create_index("ix_jobs_conversation_id", "jobs", ["conversation_id"])
    op.create_index("ix_jobs_queue", "jobs", ["status", "position"])
    op.create_table(
        "devices",
        sa.Column("id", text(), primary_key=True),
        sa.Column("name", text(), nullable=False),
        sa.Column("token_hash", text(), nullable=False, unique=True),
        sa.Column("created_at", integer(), nullable=False),
        sa.Column("last_seen_at", integer(), nullable=False),
        sa.Column("revoked_at", integer()),
    )
    op.create_table(
        "pairing_codes",
        sa.Column("code_hash", text(), primary_key=True),
        sa.Column("expires_at", integer(), nullable=False),
    )
    op.create_table(
        "settings",
        sa.Column("key", text(), primary_key=True),
        sa.Column("value", sa.JSON(), nullable=False),
    )
