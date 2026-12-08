from datetime import date

from quantedge.backend.database import Base, create_database_engine, create_session_factory
from quantedge.backend.jobs.celery_app import celery_app
from quantedge.backend.jobs.execution import _mark_running
from quantedge.backend.models import BacktestRun, Strategy, StrategyVersion, User


def test_redelivered_worker_job_can_resume_a_running_backtest() -> None:
    engine = create_database_engine("sqlite://")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    with session_factory() as session:
        user = User(email="worker@example.com", password_hash="hashed")
        strategy = Strategy(owner=user, name="Worker recovery")
        strategy.versions.append(
            StrategyVersion(
                version="1.0",
                identifier="momentum",
                module="quantedge.backtesting.strategies",
                class_name="MomentumStrategy",
                parameters={"lookback": 2},
            )
        )
        session.add_all([user, strategy])
        session.flush()
        version = strategy.versions[0]
        run = BacktestRun(
            owner_id=user.id,
            strategy_version_id=version.id,
            symbols=["RELIANCE.NS"],
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 2),
            initial_capital=1000,
            config={},
            status="running",
        )
        session.add(run)
        session.commit()
        run_id = run.id

    assert _mark_running(run_id, session_factory) is None
    snapshot = _mark_running(run_id, session_factory, allow_recovery=True)
    assert snapshot is not None
    assert snapshot["identifier"] == "momentum"

    engine.dispose()


def test_celery_rejects_lost_workers_and_visibility_exceeds_task_timeout() -> None:
    assert celery_app.conf.task_acks_late is True
    assert celery_app.conf.task_reject_on_worker_lost is True
    assert celery_app.conf.visibility_timeout > celery_app.conf.task_time_limit
