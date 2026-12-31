import inspect
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, HTTPException, Request
from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from interactive_video_backend_core.logic import (
    AbstractStreamSigner,
    AbstractStreamTokenAuditHook,
    StreamAuthorizationError,
    issue_stream_token,
    refresh_stream_token,
)
from interactive_video_backend_core.models import (
    PlaybackEntitlement,
    RefreshReason,
    StreamTokenRequest,
    StreamTokenResponse,
)


class StreamTokenPayload(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    session_id: str
    video_id: str
    segment_id: str | None = None
    ttl_seconds: int = Field(default=300, ge=30, le=900)
    reason: RefreshReason | None = None
    failed_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("failed_url", "failedUrl"),
        serialization_alias="failedUrl",
        min_length=1,
    )
    status_code: int | None = Field(
        default=None,
        validation_alias=AliasChoices("status_code", "statusCode"),
        serialization_alias="statusCode",
        ge=100,
        le=599,
    )
    current_time: float | None = Field(
        default=None,
        validation_alias=AliasChoices("current_time", "currentTime"),
        serialization_alias="currentTime",
        ge=0,
    )


EntitlementChecker = Callable[
    [Request, StreamTokenPayload],
    PlaybackEntitlement | Awaitable[PlaybackEntitlement],
]


def create_router(
    *,
    stream_signer: AbstractStreamSigner,
    entitlement_checker: EntitlementChecker,
    audit_hook: AbstractStreamTokenAuditHook | None = None,
) -> APIRouter:
    """Create stream token routes using host-provided authorization and signing."""
    router = APIRouter()

    async def create_token(
        payload: StreamTokenPayload,
        request: Request,
        *,
        refresh: bool,
    ) -> StreamTokenResponse:
        entitlement_result = entitlement_checker(request, payload)
        if inspect.isawaitable(entitlement_result):
            entitlement = await entitlement_result
        else:
            entitlement = entitlement_result

        if not isinstance(entitlement, PlaybackEntitlement):
            raise TypeError("entitlement_checker must return a PlaybackEntitlement.")

        token_request = StreamTokenRequest(
            user_id=entitlement.user_id,
            session_id=payload.session_id,
            video_id=payload.video_id,
            segment_id=payload.segment_id,
            ttl_seconds=payload.ttl_seconds,
            reason=payload.reason,
            failed_url=payload.failed_url,
            status_code=payload.status_code,
            current_time=payload.current_time,
        )
        issue = refresh_stream_token if refresh else issue_stream_token
        try:
            return await issue(
                token_request,
                entitlement,
                stream_signer,
                audit_hook=audit_hook,
            )
        except StreamAuthorizationError as error:
            raise HTTPException(status_code=403, detail=str(error)) from error

    @router.post(
        "/stream-token",
        response_model=StreamTokenResponse,
        response_model_by_alias=True,
    )
    async def issue_token(
        payload: StreamTokenPayload,
        request: Request,
    ) -> StreamTokenResponse:
        return await create_token(payload, request, refresh=False)

    @router.post(
        "/stream-token/refresh",
        response_model=StreamTokenResponse,
        response_model_by_alias=True,
    )
    async def refresh_token(
        payload: StreamTokenPayload,
        request: Request,
    ) -> StreamTokenResponse:
        return await create_token(payload, request, refresh=True)

    return router
