"""Create QuantEdge application tables and initial NSE instrument catalog."""

from typing import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

uuid_type = sa.Uuid(as_uuid=True)
json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "instruments",
        sa.Column("symbol", sa.String(length=32), primary_key=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("exchange", sa.String(length=16), nullable=False, server_default="NSE"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.bulk_insert(
        sa.table(
            "instruments",
            sa.column("symbol", sa.String),
            sa.column("name", sa.String),
            sa.column("exchange", sa.String),
            sa.column("is_active", sa.Boolean),
        ),
        [
            {"symbol": "RELIANCE.NS", "name": "Reliance Industries", "exchange": "NSE", "is_active": True},
            {"symbol": "TCS.NS", "name": "Tata Consultancy Services", "exchange": "NSE", "is_active": True},
            {"symbol": "HDFCBANK.NS", "name": "HDFC Bank", "exchange": "NSE", "is_active": True},
            {"symbol": "ASIANPAINT.NS", "name": "Asian Paints", "exchange": "NSE", "is_active": True},
            {"symbol": "TATAMOTORS.NS", "name": "Tata Motors", "exchange": "NSE", "is_active": True},
        ],
    )

    op.create_table(
        "projects",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("owner_id", uuid_type, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=2000)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_projects_owner_created", "projects", ["owner_id", "created_at"])

    op.create_table(
        "strategies",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("owner_id", uuid_type, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", uuid_type, sa.ForeignKey("projects.id", ondelete="SET NULL")),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=2000)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_strategies_owner_created", "strategies", ["owner_id", "created_at"])

    op.create_table(
        "strategy_versions",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("strategy_id", uuid_type, sa.ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=False),
        sa.Column("identifier", sa.String(length=64), nullable=False),
        sa.Column("module", sa.String(length=256), nullable=False),
        sa.Column("class_name", sa.String(length=128), nullable=False),
        sa.Column("parameters", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("strategy_id", "version", name="uq_strategy_version"),
    )

    op.create_table(
        "backtest_runs",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("owner_id", uuid_type, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("strategy_version_id", uuid_type, sa.ForeignKey("strategy_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("symbols", json_type, nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("initial_capital", sa.Float(), nullable=False),
        sa.Column("config", json_type, nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="queued"),
        sa.Column("job_id", sa.String(length=128)),
        sa.Column("error_message", sa.String(length=2000)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_backtest_runs_owner_created", "backtest_runs", ["owner_id", "created_at"])

    op.create_table(
        "backtest_results",
        sa.Column("run_id", uuid_type, sa.ForeignKey("backtest_runs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("payload", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "experiment_metadata",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("run_id", uuid_type, sa.ForeignKey("backtest_runs.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("metadata_json", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "portfolio_configurations",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("owner_id", uuid_type, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("symbols", json_type, nullable=False),
        sa.Column("weights", json_type, nullable=False),
        sa.Column("constraints", json_type, nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("investment_capital", sa.Float(), nullable=False),
        sa.Column("objective", sa.String(length=32), nullable=False),
        sa.Column("expected_return", sa.Float(), nullable=False),
        sa.Column("volatility", sa.Float(), nullable=False),
        sa.Column("sharpe_ratio", sa.Float()),
        sa.Column("periods_per_year", sa.Integer(), nullable=False, server_default="252"),
        sa.Column("risk_free_rate", sa.Float(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_portfolios_owner_created",
        "portfolio_configurations",
        ["owner_id", "created_at"],
    )
    op.create_table(
        "portfolio_holdings",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("portfolio_id", uuid_type, sa.ForeignKey("portfolio_configurations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False),
        sa.Column("allocation", sa.Float(), nullable=False),
        sa.UniqueConstraint("portfolio_id", "symbol", name="uq_portfolio_holding"),
    )


def downgrade() -> None:
    op.drop_table("portfolio_holdings")
    op.drop_index("ix_portfolios_owner_created", table_name="portfolio_configurations")
    op.drop_table("portfolio_configurations")
    op.drop_table("experiment_metadata")
    op.drop_table("backtest_results")
    op.drop_index("ix_backtest_runs_owner_created", table_name="backtest_runs")
    op.drop_table("backtest_runs")
    op.drop_table("strategy_versions")
    op.drop_index("ix_strategies_owner_created", table_name="strategies")
    op.drop_table("strategies")
    op.drop_index("ix_projects_owner_created", table_name="projects")
    op.drop_table("projects")
    op.drop_table("instruments")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
