"""Environment-backed backend settings; no credentials are embedded in source."""

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./quantedge.db"
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret_key: str | None = None
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    backtest_timeout_seconds: int = 600

    @classmethod
    def from_environment(cls) -> "Settings":
        minutes = _positive_int("QUANTEDGE_ACCESS_TOKEN_EXPIRE_MINUTES", 30)
        timeout = _positive_int("QUANTEDGE_BACKTEST_TIMEOUT_SECONDS", 600)
        return cls(
            database_url=os.environ.get(
                "QUANTEDGE_DATABASE_URL", "sqlite:///./quantedge.db"
            ),
            redis_url=os.environ.get(
                "QUANTEDGE_REDIS_URL", "redis://localhost:6379/0"
            ),
            jwt_secret_key=os.environ.get("QUANTEDGE_JWT_SECRET"),
            jwt_algorithm="HS256",
            access_token_expire_minutes=minutes,
            backtest_timeout_seconds=timeout,
        )

    def validate_auth(self) -> None:
        if self.jwt_secret_key is None or len(self.jwt_secret_key) < 32:
            raise RuntimeError(
                "QUANTEDGE_JWT_SECRET must be configured with at least 32 characters."
            )
        if self.jwt_algorithm != "HS256":
            raise RuntimeError("Only HS256 access-token signing is supported.")


def _positive_int(variable: str, default: int) -> int:
    value = os.environ.get(variable)
    if value is None:
        return default
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"{variable} must be a positive integer.") from exc
    if parsed < 1:
        raise ValueError(f"{variable} must be a positive integer.")
    return parsed
