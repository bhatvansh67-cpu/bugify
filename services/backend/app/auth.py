from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass, field

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.errors import ForbiddenError, UnauthorizedError
from app.models import AccessScope


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass
class AuthContext:
    subject: str = "local-dev"
    allow_all: bool = True
    allowed_repository_ids: set[str] = field(default_factory=set)

    def can_access_repo(self, repository_id: str) -> bool:
        return self.allow_all or repository_id in self.allowed_repository_ids

    def require_repo(self, repository_id: str) -> None:
        if not self.can_access_repo(repository_id):
            raise ForbiddenError(f"Access denied for repository '{repository_id}'.")


def resolve_auth_context(
    db: Session,
    token: str | None,
) -> AuthContext:
    settings = get_settings()
    if not token:
        if settings.auth_required:
            raise UnauthorizedError("Missing API token. Provide Authorization: Bearer <token> or X-API-Key.")
        return AuthContext(subject="anonymous-local", allow_all=True)

    # Constant-time check against configured master key
    if settings.api_master_key and hmac.compare_digest(token, settings.api_master_key):
        return AuthContext(subject="master-key", allow_all=True)

    digest = hash_token(token)
    scope = db.scalar(
        select(AccessScope).where(AccessScope.token_hash == digest, AccessScope.is_active.is_(True))
    )
    if scope is None:
        raise UnauthorizedError("Invalid or inactive API token.")

    return AuthContext(
        subject=scope.name,
        allow_all=scope.allow_all,
        allowed_repository_ids=set(scope.allowed_repository_ids or []),
    )


def get_auth_context(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> AuthContext:
    token: str | None = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif x_api_key:
        token = x_api_key.strip()
    return resolve_auth_context(db, token)
