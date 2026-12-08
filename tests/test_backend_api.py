from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from quantedge.backend.app import create_app
from quantedge.backend.database import Base, create_database_engine, create_session_factory
from quantedge.backend.models import Instrument
from quantedge.backend.settings import Settings


@pytest.fixture
def backend():
    engine = create_database_engine("sqlite://")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        session.add_all(
            [
                Instrument(symbol="RELIANCE.NS", name="Reliance Industries"),
                Instrument(symbol="TCS.NS", name="Tata Consultancy Services"),
                Instrument(symbol="HDFCBANK.NS", name="HDFC Bank"),
                Instrument(symbol="ASIANPAINT.NS", name="Asian Paints"),
                Instrument(symbol="TATAMOTORS.NS", name="Tata Motors"),
            ]
        )
        session.commit()
    queued: list[str] = []

    def enqueue(run_id: str):
        queued.append(run_id)
        return SimpleNamespace(id=f"task-{len(queued)}")

    app = create_app(
        settings=Settings(
            database_url="sqlite://",
            redis_url="redis://localhost:6379/0",
            jwt_secret_key="test-signing-key-with-at-least-32-characters",
        ),
        session_factory=session_factory,
        enqueue_backtest=enqueue,
    )
    with TestClient(app) as client:
        yield client, session_factory, queued
    engine.dispose()


def register_and_login(client: TestClient, email: str = "alice@example.com") -> str:
    response = client.post(
        "/auth/register",
        json={"email": email, "password": "correct-horse-battery-42"},
    )
    assert response.status_code == 201, response.text
    login = client.post(
        "/auth/login",
        json={"email": email, "password": "correct-horse-battery-42"},
    )
    assert login.status_code == 200, login.text
    return login.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_registration_login_and_token_protection(backend) -> None:
    client, session_factory, _ = backend
    unauthenticated = client.get("/projects")
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "unauthorized"

    token = register_and_login(client)
    profile = client.get("/auth/me", headers=auth(token))
    assert profile.status_code == 200
    assert profile.json()["email"] == "alice@example.com"
    assert "password_hash" not in profile.json()

    bad_login = client.post(
        "/auth/login",
        json={"email": "alice@example.com", "password": "incorrect-password"},
    )
    assert bad_login.status_code == 401
    assert bad_login.json()["error"]["code"] == "invalid_credentials"

    from quantedge.backend.models import User
    from quantedge.backend.services.authentication import password_hasher

    with session_factory() as session:
        user = session.query(User).filter_by(email="alice@example.com").one()
        assert user.password_hash != "correct-horse-battery-42"
        assert password_hasher.verify(
            "correct-horse-battery-42", user.password_hash
        )


def test_invalid_and_expired_tokens_are_rejected(backend) -> None:
    client, _, _ = backend
    secret = "test-signing-key-with-at-least-32-characters"
    expired = jwt.encode(
        {
            "sub": str(uuid4()),
            "exp": datetime.now(timezone.utc) - timedelta(seconds=1),
        },
        secret,
        algorithm="HS256",
    )

    for token in ("not-a-jwt", expired):
        response = client.get("/projects", headers=auth(token))
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthorized"


def test_invalid_and_unknown_resource_ids_are_handled(backend) -> None:
    client, _, _ = backend
    token = register_and_login(client)

    malformed = client.get("/backtests/not-a-uuid", headers=auth(token))
    missing = client.get(f"/backtests/{uuid4()}", headers=auth(token))

    assert malformed.status_code == 422
    assert missing.status_code == 404


def test_registration_validation_and_duplicate_account_error(backend) -> None:
    client, _, _ = backend
    invalid = client.post(
        "/auth/register",
        json={"email": "not-an-email", "password": "short"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "request_validation_failed"

    register_and_login(client)
    duplicate = client.post(
        "/auth/register",
        json={"email": "ALICE@example.com", "password": "another-valid-password"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "email_in_use"


def test_resource_names_must_not_be_blank(backend) -> None:
    client, _, _ = backend
    token = register_and_login(client)
    headers = auth(token)

    project = client.post("/projects", headers=headers, json={"name": "   "})
    strategy = client.post(
        "/strategies",
        headers=headers,
        json={"name": "   ", "identifier": "momentum", "version": "1.0"},
    )
    portfolio = client.post(
        "/portfolios/optimize",
        headers=headers,
        json={
            "name": "   ",
            "symbols": ["RELIANCE.NS", "TCS.NS"],
            "start_date": "2024-01-01",
            "end_date": "2024-01-05",
            "investment_capital": 1000,
        },
    )

    assert project.status_code == 422
    assert strategy.status_code == 422
    assert portfolio.status_code == 422
    assert all(
        response.json()["error"]["code"] == "request_validation_failed"
        for response in (project, strategy, portfolio)
    )


def test_project_authorization_and_strategy_trust_allowlist(backend) -> None:
    client, _, _ = backend
    alice = register_and_login(client, "alice@example.com")
    project = client.post(
        "/projects",
        headers=auth(alice),
        json={"name": "Research", "description": "Owned project"},
    )
    assert project.status_code == 201
    assert len(client.get("/projects", headers=auth(alice)).json()) == 1

    bob = register_and_login(client, "bob@example.com")
    assert client.get("/projects", headers=auth(bob)).json() == []

    denied_project = client.post(
        "/strategies",
        headers=auth(bob),
        json={
            "name": "Cross-tenant",
            "project_id": project.json()["id"],
            "identifier": "momentum",
            "version": "1.0",
        },
    )
    assert denied_project.status_code == 404

    untrusted = client.post(
        "/strategies",
        headers=auth(alice),
        json={
            "name": "Arbitrary code",
            "identifier": "custom",
            "version": "1.0",
            "module": "os",
            "class_name": "system",
        },
    )
    assert untrusted.status_code == 422

    strategy = client.post(
        "/strategies",
        headers=auth(alice),
        json={
            "name": "Momentum",
            "project_id": project.json()["id"],
            "identifier": "momentum",
            "version": "1.0",
            "parameters": {"lookback": 2, "top_n": 1},
        },
    )
    assert strategy.status_code == 201, strategy.text
    assert strategy.json()["versions"][0]["identifier"] == "momentum"
    assert client.get(
        f"/strategies/{strategy.json()['id']}", headers=auth(bob)
    ).status_code == 404


def test_stock_catalog_and_market_data_route(backend, monkeypatch) -> None:
    client, _, _ = backend
    token = register_and_login(client)
    catalog = client.get("/stocks", headers=auth(token))
    assert catalog.status_code == 200
    assert len(catalog.json()) == 5

    from quantedge.backend.services import market_data

    monkeypatch.setattr(
        market_data,
        "get_stock_data",
        lambda symbol, start, end: pd.DataFrame(
            {
                "date": [pd.Timestamp("2024-01-02")],
                "symbol": [symbol],
                "open": [10.0],
                "high": [11.0],
                "low": [9.0],
                "close": [10.5],
                "adjusted_close": [10.4],
                "volume": [100],
            }
        ),
    )
    response = client.get(
        "/market-data/RELIANCE.NS",
        params={"start_date": "2024-01-01", "end_date": "2024-01-31"},
        headers=auth(token),
    )
    assert response.status_code == 200
    assert response.json()[0]["adjusted_close"] == 10.4
    invalid = client.get(
        "/market-data/UNKNOWN.NS",
        params={"start_date": "2024-01-01", "end_date": "2024-01-31"},
        headers=auth(token),
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "invalid_symbol"


def test_backtest_submission_status_and_owner_scoped_results(backend) -> None:
    client, _, queued = backend
    alice = register_and_login(client)
    strategy = client.post(
        "/strategies",
        headers=auth(alice),
        json={
            "name": "Momentum",
            "identifier": "momentum",
            "version": "1.0",
            "parameters": {"lookback": 2, "top_n": 1},
        },
    ).json()
    version_id = strategy["versions"][0]["id"]
    payload = {
        "strategy_version_id": version_id,
        "symbols": ["RELIANCE.NS"],
        "start_date": "2024-01-01",
        "end_date": "2024-01-05",
        "initial_capital": 100000,
    }
    submitted = client.post("/backtests", json=payload, headers=auth(alice))
    assert submitted.status_code == 202, submitted.text
    assert submitted.json()["status"] == "queued"
    assert queued == [submitted.json()["id"]]
    assert client.get(
        f"/backtests/{submitted.json()['id']}/results", headers=auth(alice)
    ).status_code == 409

    bob = register_and_login(client, "bob@example.com")
    hidden = client.get(
        f"/backtests/{submitted.json()['id']}", headers=auth(bob)
    )
    assert hidden.status_code == 404


def test_background_backtest_persists_results_and_tracks_failures(
    backend, monkeypatch
) -> None:
    client, session_factory, _ = backend
    token = register_and_login(client)
    strategy = client.post(
        "/strategies",
        headers=auth(token),
        json={
            "name": "Fast momentum",
            "identifier": "momentum",
            "version": "1.0",
            "parameters": {
                "lookback": 1,
                "top_n": 1,
                "weight_per_asset": 0.2,
            },
        },
    ).json()
    request = {
        "strategy_version_id": strategy["versions"][0]["id"],
        "symbols": ["RELIANCE.NS"],
        "start_date": "2024-01-01",
        "end_date": "2024-01-04",
        "initial_capital": 10000,
        "max_position_fraction": 0.5,
    }
    submitted = client.post("/backtests", json=request, headers=auth(token))
    run_id = submitted.json()["id"]

    dates = pd.date_range("2024-01-01", periods=4, freq="D")
    prices = [100.0, 101.0, 102.0, 104.0]
    bars = pd.DataFrame(
        {
            "date": dates,
            "symbol": "RELIANCE.NS",
            "open": prices,
            "high": [price * 1.01 for price in prices],
            "low": [price * 0.99 for price in prices],
            "close": prices,
            "adjusted_close": prices,
            "volume": [10000] * len(dates),
        }
    )
    from quantedge.backend.jobs import execution
    from quantedge.backend.settings import Settings

    def canned_data(*args):
        del args
        return bars

    monkeypatch.setattr(execution, "get_multiple_stocks", canned_data)
    test_settings = Settings(
        database_url="sqlite://",
        redis_url="redis://localhost:6379/0",
        jwt_secret_key="test-signing-key-with-at-least-32-characters",
    )
    execution.execute_backtest(
        run_id, session_factory=session_factory, settings=test_settings
    )
    status_response = client.get(f"/backtests/{run_id}", headers=auth(token))
    assert status_response.json()["status"] == "completed"
    result_response = client.get(
        f"/backtests/{run_id}/results", headers=auth(token)
    )
    assert result_response.status_code == 200
    assert "portfolio_history" in result_response.json()["results"]

    failed_request = {**request, "start_date": "2024-01-01"}
    failed_run = client.post(
        "/backtests", json=failed_request, headers=auth(token)
    ).json()

    def broken_data(*args):
        del args
        raise RuntimeError("internal provider error")

    monkeypatch.setattr(execution, "get_multiple_stocks", broken_data)
    execution.execute_backtest(
        failed_run["id"],
        session_factory=session_factory,
        settings=test_settings,
    )
    failed_status = client.get(
        f"/backtests/{failed_run['id']}", headers=auth(token)
    ).json()
    assert failed_status["status"] == "failed"
    assert failed_status["error_message"] == (
        "Backtest execution failed; consult service logs."
    )


def test_backtest_request_validation_and_queue_failure(backend) -> None:
    client, session_factory, _ = backend
    token = register_and_login(client)
    strategy = client.post(
        "/strategies",
        headers=auth(token),
        json={
            "name": "SMA",
            "identifier": "sma_crossover",
            "version": "1.0",
        },
    ).json()
    version_id = strategy["versions"][0]["id"]
    invalid = client.post(
        "/backtests",
        headers=auth(token),
        json={
            "strategy_version_id": version_id,
            "symbols": ["RELIANCE.NS", "RELIANCE.NS"],
            "start_date": "2024-02-01",
            "end_date": "2024-01-01",
            "initial_capital": 0,
        },
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "request_validation_failed"
    duplicate_aliases = client.post(
        "/backtests",
        headers=auth(token),
        json={
            "strategy_version_id": version_id,
            "symbols": ["reliance", "RELIANCE.NS"],
            "start_date": "2024-01-01",
            "end_date": "2024-01-05",
            "initial_capital": 10000,
        },
    )
    assert duplicate_aliases.status_code == 422
    assert duplicate_aliases.json()["error"]["code"] == "duplicate_symbols"

    from quantedge.backend.errors import BackendError
    from quantedge.backend.services.backtests import BacktestService
    from quantedge.backend.models import User

    with session_factory() as session:
        user = session.query(User).filter_by(email="alice@example.com").one()
        request = {
            "strategy_version_id": version_id,
            "symbols": ["RELIANCE.NS"],
            "start_date": date(2024, 1, 1),
            "end_date": date(2024, 1, 5),
            "initial_capital": 10000,
        }
        from quantedge.backend.schemas import BacktestCreate

        model = BacktestCreate(**request)

        def fail_enqueue(_):
            raise RuntimeError("redis is unavailable")

        with pytest.raises(BackendError) as caught:
            BacktestService(session).submit(user, model, fail_enqueue)
        assert caught.value.code == "job_submission_failed"


def test_portfolio_optimization_persistence_and_risk_route(backend, monkeypatch) -> None:
    client, _, _ = backend
    token = register_and_login(client)
    dates = pd.date_range("2024-01-01", periods=12, freq="D")
    first_returns = [
        0.01, -0.02, 0.03, -0.01, 0.04, 0.02,
        -0.03, 0.02, 0.01, 0.03, -0.01, 0.02,
    ]
    second_returns = [
        -0.01, 0.01, 0.02, 0.03, -0.02, 0.01,
        0.02, -0.01, 0.03, -0.02, 0.01, 0.02,
    ]
    rows = []
    for symbol, values in (
        ("RELIANCE.NS", first_returns),
        ("TCS.NS", second_returns),
    ):
        prices = 100 * pd.Series([(1 + value) for value in values]).cumprod()
        for timestamp, price in zip(dates, prices, strict=True):
            rows.append(
                {
                    "date": timestamp,
                    "symbol": symbol,
                    "adjusted_close": float(price),
                }
            )
    from quantedge.backend.services import portfolios

    monkeypatch.setattr(
        portfolios,
        "get_multiple_stocks",
        lambda symbols, start, end: pd.DataFrame(rows),
    )
    response = client.post(
        "/portfolios/optimize",
        headers=auth(token),
        json={
            "name": "Test portfolio",
            "symbols": ["RELIANCE.NS", "TCS.NS"],
            "start_date": "2024-01-01",
            "end_date": "2024-01-12",
            "investment_capital": 500000,
            "objective": "minimum_variance",
            "min_weight": 0.1,
            "max_weight": 0.9,
            "periods_per_year": 12,
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert sum(holding["weight"] for holding in body["holdings"]) == pytest.approx(1)
    assert sum(holding["allocation"] for holding in body["holdings"]) == pytest.approx(
        500000
    )
    stored = client.get(f"/portfolios/{body['id']}", headers=auth(token))
    assert stored.status_code == 200
    risk = client.get(f"/risk/{body['id']}", headers=auth(token))
    assert risk.status_code == 200, risk.text
    assert risk.json()["portfolio_id"] == body["id"]
    assert risk.json()["annualized_volatility"] >= 0

    other_user = register_and_login(client, "bob@example.com")
    assert client.get(
        f"/portfolios/{body['id']}", headers=auth(other_user)
    ).status_code == 404
    assert client.get(
        f"/risk/{body['id']}", headers=auth(other_user)
    ).status_code == 404


def test_openapi_docs_are_available(backend) -> None:
    client, _, _ = backend
    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    paths = schema.json()["paths"]
    assert "/backtests" in paths
    assert "/portfolios/optimize" in paths
