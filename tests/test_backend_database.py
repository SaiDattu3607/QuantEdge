from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from quantedge.backend.database import Base, create_database_engine, create_session_factory
from quantedge.backend.models import (
    BacktestResult,
    BacktestRun,
    ExperimentMetadata,
    PortfolioConfiguration,
    PortfolioHolding,
    Project,
    Strategy,
    StrategyVersion,
    User,
)


def test_sqlite_enforces_foreign_keys_and_rejects_orphan_rows() -> None:
    engine = create_database_engine("sqlite://")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    with session_factory() as session:
        assert session.execute(text("PRAGMA foreign_keys")).scalar_one() == 1
        session.add(Project(owner_id=uuid4(), name="orphan"))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

    engine.dispose()


def test_database_relationships_persist_and_cascade() -> None:
    engine = create_database_engine("sqlite://")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    with session_factory() as session:
        user = User(email="cascade@example.com", password_hash="hashed")
        session.add(user)
        session.flush()

        project = Project(owner_id=user.id, name="Research")
        strategy = Strategy(owner_id=user.id, name="Momentum", project=project)
        version = StrategyVersion(
            version="1.0",
            identifier="momentum",
            module="quantedge.backtesting.strategies",
            class_name="MomentumStrategy",
            parameters={},
        )
        strategy.versions.append(version)
        session.add_all([project, strategy])
        session.flush()

        run = BacktestRun(
            owner_id=user.id,
            strategy_version_id=version.id,
            symbols=["RELIANCE.NS"],
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 2),
            initial_capital=1000,
            config={},
            status="completed",
        )
        portfolio = PortfolioConfiguration(
            owner_id=user.id,
            name="Portfolio",
            symbols=["RELIANCE.NS"],
            weights={"RELIANCE.NS": 1.0},
            constraints={},
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 2),
            investment_capital=1000,
            objective="minimum_variance",
            expected_return=0,
            volatility=0,
        )
        portfolio.holdings.append(
            PortfolioHolding(symbol="RELIANCE.NS", weight=1.0, allocation=1000)
        )
        session.add_all([run, portfolio])
        session.flush()
        run.results = BacktestResult(payload={"metrics": {}})
        run.experiment = ExperimentMetadata(metadata_json={"version": "1"})
        session.commit()

        run_id = run.id
        portfolio_id = portfolio.id
        strategy_id = strategy.id
        project_id = project.id

        session.expire_all()
        assert session.get(BacktestRun, run_id).results.payload == {"metrics": {}}
        assert len(session.get(PortfolioConfiguration, portfolio_id).holdings) == 1

        session.delete(session.get(Project, project_id))
        session.flush()
        assert session.get(Strategy, strategy_id).project_id is None

        session.delete(session.get(PortfolioConfiguration, portfolio_id))
        session.flush()
        assert session.query(PortfolioHolding).count() == 0

        session.delete(session.get(BacktestRun, run_id))
        session.flush()
        assert session.query(BacktestResult).count() == 0
        assert session.query(ExperimentMetadata).count() == 0

        session.delete(session.get(User, user.id))
        session.commit()
        assert session.query(Strategy).count() == 0
        assert session.query(StrategyVersion).count() == 0

    engine.dispose()
