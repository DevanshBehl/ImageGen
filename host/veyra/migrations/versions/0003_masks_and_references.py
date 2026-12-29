import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.create_table(
        "masks",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("conversation_id", sa.String(),
                  sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_image_id", sa.String(), sa.ForeignKey("images.id"), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
    )
    op.create_index("ix_masks_conversation_id", "masks", ["conversation_id"])
    # Written as SQL because SQLite only accepts a foreign key inside ADD COLUMN itself.
    op.execute("ALTER TABLE jobs ADD COLUMN mask_id VARCHAR REFERENCES masks (id)")
    op.add_column("jobs", sa.Column("reference_ids", sa.JSON()))
