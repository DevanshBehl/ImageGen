import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.add_column("jobs", sa.Column("runtime", sa.JSON()))
    op.add_column("images", sa.Column("upload_key", sa.String()))
    op.create_index("ix_images_upload_key", "images", ["upload_key"], unique=True)
