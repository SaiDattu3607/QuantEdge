"""Authentication and database dependencies for API routes."""

from collections.abc import Generator
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from quantedge.backend.database import get_db
from quantedge.backend.errors import BackendError
from quantedge.backend.models import User
from quantedge.backend.repositories import UserRepository

bearer_scheme = HTTPBearer(auto_error=False)


def current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=401,
            detail="Bearer access token required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    settings = request.app.state.settings
    try:
        settings.validate_auth()
        payload = jwt.decode(
            credentials.credentials,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "sub"]},
        )
        user_id = UUID(payload["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise HTTPException(
            status_code=401,
            detail="Access token is invalid or expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    except RuntimeError as exc:
        raise BackendError(503, "auth_not_configured", str(exc)) from exc

    user = UserRepository(session).by_id(user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail="Access token is invalid or expired.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_session(request: Request) -> Generator[Session, None, None]:
    yield from get_db(request)
