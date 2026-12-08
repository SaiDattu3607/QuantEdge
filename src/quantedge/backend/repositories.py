"""Database query layer; authorization filters are applied to owner-scoped reads."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from quantedge.backend.models import (
    BacktestRun,
    Instrument,
    PortfolioConfiguration,
    Project,
    Strategy,
    StrategyVersion,
    User,
)


class UserRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def by_email(self, email: str) -> User | None:
        return self.session.scalar(select(User).where(User.email == email))

    def by_id(self, user_id: UUID) -> User | None:
        return self.session.get(User, user_id)


class InstrumentRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_active(self) -> list[Instrument]:
        statement = select(Instrument).where(Instrument.is_active.is_(True)).order_by(
            Instrument.exchange, Instrument.symbol
        )
        return list(self.session.scalars(statement))


class ProjectRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, owner_id: UUID, name: str, description: str | None) -> Project:
        project = Project(owner_id=owner_id, name=name, description=description)
        self.session.add(project)
        return project

    def list_owned(self, owner_id: UUID) -> list[Project]:
        statement = (
            select(Project)
            .where(Project.owner_id == owner_id)
            .order_by(Project.created_at.desc(), Project.id)
        )
        return list(self.session.scalars(statement))

    def get_owned(self, project_id: UUID, owner_id: UUID) -> Project | None:
        statement = select(Project).where(
            Project.id == project_id, Project.owner_id == owner_id
        )
        return self.session.scalar(statement)


class StrategyRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(
        self,
        *,
        owner_id: UUID,
        project_id: UUID | None,
        name: str,
        description: str | None,
        identifier: str,
        version: str,
        module: str,
        class_name: str,
        parameters: dict,
    ) -> Strategy:
        strategy = Strategy(
            owner_id=owner_id,
            project_id=project_id,
            name=name,
            description=description,
        )
        strategy.versions.append(
            StrategyVersion(
                version=version,
                identifier=identifier,
                module=module,
                class_name=class_name,
                parameters=parameters,
            )
        )
        self.session.add(strategy)
        return strategy

    def get_owned(self, strategy_id: UUID, owner_id: UUID) -> Strategy | None:
        statement = (
            select(Strategy)
            .where(Strategy.id == strategy_id, Strategy.owner_id == owner_id)
            .options(selectinload(Strategy.versions))
        )
        return self.session.scalar(statement)

    def get_version_owned(
        self, version_id: UUID, owner_id: UUID
    ) -> StrategyVersion | None:
        statement = (
            select(StrategyVersion)
            .join(Strategy, Strategy.id == StrategyVersion.strategy_id)
            .where(
                StrategyVersion.id == version_id,
                Strategy.owner_id == owner_id,
            )
        )
        return self.session.scalar(statement)

    def get_version(self, version_id: UUID) -> StrategyVersion | None:
        return self.session.get(StrategyVersion, version_id)


class BacktestRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, run: BacktestRun) -> BacktestRun:
        self.session.add(run)
        return run

    def get_owned(self, run_id: UUID, owner_id: UUID) -> BacktestRun | None:
        statement = (
            select(BacktestRun)
            .where(BacktestRun.id == run_id, BacktestRun.owner_id == owner_id)
            .options(
                selectinload(BacktestRun.results),
                selectinload(BacktestRun.experiment),
            )
        )
        return self.session.scalar(statement)


class PortfolioRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create(self, portfolio: PortfolioConfiguration) -> PortfolioConfiguration:
        self.session.add(portfolio)
        return portfolio

    def get_owned(
        self, portfolio_id: UUID, owner_id: UUID
    ) -> PortfolioConfiguration | None:
        statement = (
            select(PortfolioConfiguration)
            .where(
                PortfolioConfiguration.id == portfolio_id,
                PortfolioConfiguration.owner_id == owner_id,
            )
            .options(selectinload(PortfolioConfiguration.holdings))
        )
        return self.session.scalar(statement)
