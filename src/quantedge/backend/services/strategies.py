"""Trusted built-in strategy registration and owner-scoped retrieval."""

import logging
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from quantedge.backend.errors import BackendError
from quantedge.backend.models import User
from quantedge.backend.repositories import ProjectRepository, StrategyRepository
from quantedge.backend.schemas import StrategyCreate
from quantedge.backtesting.strategies import builtin_strategy

logger = logging.getLogger(__name__)


class StrategyService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.strategies = StrategyRepository(session)
        self.projects = ProjectRepository(session)

    def create(self, user: User, request: StrategyCreate):
        if request.project_id is not None and self.projects.get_owned(
            request.project_id, user.id
        ) is None:
            raise BackendError(404, "project_not_found", "Project not found.")
        spec = builtin_strategy(request.identifier, request.parameters)
        strategy = self.strategies.create(
            owner_id=user.id,
            project_id=request.project_id,
            name=request.name.strip(),
            description=request.description,
            identifier=spec.identifier,
            version=request.version,
            module=spec.module,
            class_name=spec.class_name,
            parameters=spec.parameters,
        )
        try:
            self.session.commit()
        except IntegrityError as exc:
            self.session.rollback()
            logger.info("Strategy version creation violated a uniqueness constraint.")
            raise BackendError(
                409, "strategy_version_conflict", "This strategy version already exists."
            ) from exc
        self.session.refresh(strategy)
        return self.strategies.get_owned(strategy.id, user.id)

    def get(self, strategy_id: UUID, user: User):
        strategy = self.strategies.get_owned(strategy_id, user.id)
        if strategy is None:
            raise BackendError(404, "strategy_not_found", "Strategy not found.")
        return strategy
