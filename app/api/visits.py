import logging
from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import visits
from app.auth.http import require_csrf
from app.core.config import Settings


logger = logging.getLogger(__name__)


class VisitRequest(BaseModel):
    path: str | None = Field(default=None, max_length=2048)
    source: str | None = Field(default=None, max_length=2048)


def build_visits_router(get_session: Callable[[], Iterator[Session]], settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/visits", tags=["visits"])
    SessionDependency = Annotated[Session, Depends(get_session)]

    @router.post("", status_code=status.HTTP_204_NO_CONTENT)
    def record_visit(body: VisitRequest, request: Request, session: SessionDependency) -> Response:
        """Count a page load without a cookie. Never fails the page: errors are logged and dropped."""
        require_csrf(request, settings)
        try:
            visits.record(session, request, "visit", body.path, body.source)
        except Exception:  # noqa: BLE001 - counting must not break the site
            session.rollback()
            logger.exception("visit_record_failed")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
