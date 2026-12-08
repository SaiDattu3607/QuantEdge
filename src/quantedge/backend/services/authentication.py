"""Registration, password verification, and signed access-token creation."""

from datetime import datetime, timedelta, timezone
import logging

import jwt
from pwdlib import PasswordHash
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from quantedge.backend.errors import BackendError
from quantedge.backend.repositories import UserRepository
from quantedge.backend.schemas import LoginRequest, UserCreate
from quantedge.backend.settings import Settings

logger = logging.getLogger(__name__)
password_hasher = PasswordHash.recommended()


class AuthenticationService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.users = UserRepository(session)

    def register(self, request: UserCreate):
        email = str(request.email).casefold()
        if self.users.by_email(email) is not None:
            raise BackendError(409, "email_in_use", "An account with this email already exists.")
        from quantedge.backend.models import User

        user = User(
            email=email,
            password_hash=password_hasher.hash(request.password.get_secret_value()),
        )
        self.session.add(user)
        try:
            self.session.commit()
        except IntegrityError as exc:
            self.session.rollback()
            logger.info("Registration rejected because email is already registered.")
            raise BackendError(
                409, "email_in_use", "An account with this email already exists."
            ) from exc
        self.session.refresh(user)
        return user

    def login(self, request: LoginRequest) -> tuple[str, int]:
        email = str(request.email).casefold()
        user = self.users.by_email(email)
        supplied_password = request.password.get_secret_value()
        if user is None or not password_hasher.verify(
            supplied_password, user.password_hash
        ):
            raise BackendError(401, "invalid_credentials", "Email or password is incorrect.")
        if not user.is_active:
            raise BackendError(403, "account_disabled", "This account is disabled.")

        try:
            self.settings.validate_auth()
        except RuntimeError as exc:
            raise BackendError(503, "auth_not_configured", str(exc)) from exc
        expires_in = self.settings.access_token_expire_minutes * 60
        now = datetime.now(timezone.utc)
        token = jwt.encode(
            {
                "sub": str(user.id),
                "iat": now,
                "exp": now + timedelta(seconds=expires_in),
            },
            self.settings.jwt_secret_key,
            algorithm=self.settings.jwt_algorithm,
        )
        return token, expires_in
