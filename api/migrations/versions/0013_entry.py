"""First-touch reporting, no identity fields."""
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = depends_on = None


def upgrade():
    op.execute("""ALTER TABLE site_enquiries ADD COLUMN IF NOT EXISTS entry_source text NOT NULL DEFAULT 'unknown';
ALTER TABLE site_enquiries ADD COLUMN IF NOT EXISTS entry_landing text NOT NULL DEFAULT 'unknown';""")


def downgrade():
    # Older app versions ignore these columns. Preserve recorded attribution.
    pass
