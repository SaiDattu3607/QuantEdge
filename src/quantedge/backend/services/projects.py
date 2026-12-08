"""Project ownership and persistence rules."""

from uuid import UUID

from sqlalchemy.orm import Session

from quantedge.backend.errors import BackendError
from quantedge.backend.models import User
from quantedge.backend.repositories import ProjectRepository
from quantedge.backend.schemas import ProjectCreate


class ProjectService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.projects = ProjectRepository(session)

    def create(self, user: User, request: ProjectCreate):
        project = self.projects.create(user.id, request.name.strip(), request.description)
        self.session.commit()
        self.session.refresh(project)
        return project

    def list(self, user: User):
        return self.projects.list_owned(user.id)

    def get_owned(self, project_id: UUID, user: User):
        project = self.projects.get_owned(project_id, user.id)
        if project is None:
            raise BackendError(404, "project_not_found", "Project not found.")
        return project
