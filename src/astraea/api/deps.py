from __future__ import annotations

import datetime as dt
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from astraea.db.models import Legislator, LegislatorClaim, LegislatorClaimStatus, User

bearer_scheme = HTTPBearer(auto_error=False)


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    sessionmaker = request.app.state.sessionmaker
    async with sessionmaker() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


async def _resolve_user(
    request: Request,
    session: AsyncSession,
    credentials: HTTPAuthorizationCredentials | None,
) -> User | None:
    if credentials is None or credentials.scheme.lower() != "bearer":
        return None

    settings = request.app.state.settings
    if not settings.mock_auth_enabled:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Authentication provider is not configured",
        )

    auth_subject = credentials.credentials.strip()
    if not auth_subject:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = (
        await session.execute(select(User).where(User.auth_subject == auth_subject))
    ).scalar_one_or_none()
    if user is not None:
        return user

    user = User(auth_subject=auth_subject, first_login_at=dt.datetime.now(dt.UTC))
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


async def get_current_user(
    request: Request,
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = await _resolve_user(request, session, credentials)
    assert user is not None
    return user


CurrentUserDep = Annotated[User, Depends(get_current_user)]


async def get_optional_current_user(
    request: Request,
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> User | None:
    return await _resolve_user(request, session, credentials)


OptionalCurrentUserDep = Annotated[User | None, Depends(get_optional_current_user)]


async def get_current_official_legislator(
    request: Request,
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> Legislator:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    settings = request.app.state.settings
    if not settings.mock_auth_enabled:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Official authentication provider is not configured",
        )

    official_subject = credentials.credentials.strip()
    prefix = "official:"
    if not official_subject.startswith(prefix):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid official bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        camara_id = int(official_subject.removeprefix(prefix))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid official bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    legislator = (
        await session.execute(select(Legislator).where(Legislator.camara_id == camara_id))
    ).scalar_one_or_none()
    if legislator is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Legislator not found")

    claim = (
        await session.execute(
            select(LegislatorClaim).where(
                LegislatorClaim.legislator_id == legislator.id,
                LegislatorClaim.official_subject == official_subject,
            )
        )
    ).scalar_one_or_none()
    if claim is None:
        claim = LegislatorClaim(
            legislator_id=legislator.id,
            official_subject=official_subject,
            status=LegislatorClaimStatus.APPROVED,
        )
        session.add(claim)
        await session.commit()
    elif claim.status != LegislatorClaimStatus.APPROVED:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Claim is not approved")

    return legislator


CurrentOfficialLegislatorDep = Annotated[Legislator, Depends(get_current_official_legislator)]
