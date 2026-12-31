from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI, HTTPException, Request

from interactive_video_labs_fastapi import create_router
from interactive_video_backend_core.logic import (
    AbstractStreamSigner,
    AbstractStreamTokenAuditHook,
)
from interactive_video_backend_core.models import (
    CdnCandidate,
    PlaybackEntitlement,
    StreamCredential,
    StreamTokenAuditEvent,
    StreamTokenRequest,
)


class FakeSigner(AbstractStreamSigner):
    def __init__(self) -> None:
        self.calls: list[datetime] = []

    async def sign(
        self,
        request: StreamTokenRequest,
        expires_at: datetime,
    ) -> StreamCredential:
        self.calls.append(expires_at)
        return StreamCredential(signed_url=f"https://cdn.example/{request.video_id}")


class RecordingAuditHook(AbstractStreamTokenAuditHook):
    def __init__(self) -> None:
        self.events: list[StreamTokenAuditEvent] = []

    async def record_event(self, event: StreamTokenAuditEvent) -> None:
        self.events.append(event)


def make_app(
    entitlement_checker,
    signer: FakeSigner,
    audit_hook: RecordingAuditHook | None = None,
) -> FastAPI:
    app = FastAPI()
    app.include_router(
        create_router(
            stream_signer=signer,
            entitlement_checker=entitlement_checker,
            audit_hook=audit_hook,
        ),
        prefix="/api/ivl",
    )
    return app


@pytest.mark.asyncio
async def test_issue_and_refresh_stream_tokens():
    signer = FakeSigner()
    hook = RecordingAuditHook()

    async def entitlement_checker(
        request: Request,
        payload,
    ) -> PlaybackEntitlement:
        assert request.url.path.startswith("/api/ivl/")
        return PlaybackEntitlement(
            user_id="user-1",
            session_id=payload.session_id,
            allowed_video_ids={payload.video_id},
        )

    app = make_app(entitlement_checker, signer, hook)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        issued = await client.post(
            "/api/ivl/stream-token",
            json={"session_id": "session-1", "video_id": "video-1"},
        )
        refreshed = await client.post(
            "/api/ivl/stream-token/refresh",
            json={"session_id": "session-1", "video_id": "video-1"},
        )

    assert issued.status_code == 200
    assert issued.json()["signed_url"] == "https://cdn.example/video-1"
    assert issued.json()["session_id"] == "session-1"
    assert refreshed.status_code == 200
    assert len(signer.calls) == 2
    assert [event.action for event in hook.events] == ["issued", "refreshed"]


@pytest.mark.asyncio
async def test_rejects_unauthorized_expired_and_invalid_requests():
    signer = FakeSigner()

    async def unauthorized_checker(
        request: Request,
        payload,
    ) -> PlaybackEntitlement:
        raise HTTPException(status_code=401, detail="Authentication required.")

    unauthorized_app = make_app(unauthorized_checker, signer)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=unauthorized_app),
        base_url="http://test",
    ) as client:
        unauthorized = await client.post(
            "/api/ivl/stream-token",
            json={"session_id": "session-1", "video_id": "video-1"},
        )

    async def expired_checker(
        request: Request,
        payload,
    ) -> PlaybackEntitlement:
        return PlaybackEntitlement(
            user_id="user-1",
            session_id=payload.session_id,
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
            allowed_video_ids={payload.video_id},
        )

    expired_app = make_app(expired_checker, signer)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=expired_app),
        base_url="http://test",
    ) as client:
        expired = await client.post(
            "/api/ivl/stream-token",
            json={"session_id": "session-1", "video_id": "video-1"},
        )
        invalid = await client.post(
            "/api/ivl/stream-token",
            json={
                "session_id": "session-1",
                "video_id": "video-1",
                "ttl_seconds": 10,
            },
        )

    assert unauthorized.status_code == 401
    assert expired.status_code == 403
    assert invalid.status_code == 422
    assert signer.calls == []


@pytest.mark.asyncio
async def test_refresh_forwards_failover_context_and_returns_aliases():
    captured_requests: list[StreamTokenRequest] = []
    hook = RecordingAuditHook()

    class MultiCdnSigner(AbstractStreamSigner):
        async def sign(
            self,
            request: StreamTokenRequest,
            expires_at: datetime,
        ) -> StreamCredential:
            captured_requests.append(request)
            return StreamCredential(
                signed_url=f"https://primary.example/{request.video_id}?sig=main",
                expires_at=expires_at,
                fallback_urls=[
                    CdnCandidate(
                        id="backup-1",
                        url=f"https://backup.example/{request.video_id}?sig=bak",
                        expires_at=expires_at,
                    )
                ],
            )

    async def entitlement_checker(
        request: Request,
        payload,
    ) -> PlaybackEntitlement:
        return PlaybackEntitlement(
            user_id="user-1",
            session_id=payload.session_id,
            allowed_video_ids={payload.video_id},
        )

    app = make_app(entitlement_checker, MultiCdnSigner(), hook)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        refreshed = await client.post(
            "/api/ivl/stream-token/refresh",
            json={
                "session_id": "session-1",
                "video_id": "video-1",
                "reason": "cdn_failover",
                "failedUrl": "https://cdn-old.example/video-1?sig=secret",
                "statusCode": 503,
                "currentTime": 42.5,
            },
        )

    assert refreshed.status_code == 200
    body = refreshed.json()
    assert isinstance(body["expiresAt"], int)
    assert body["fallbackUrls"] == [
        {
            "id": "backup-1",
            "url": "https://backup.example/video-1?sig=bak",
            "expiresAt": body["expiresAt"],
        }
    ]

    assert captured_requests[0].reason == "cdn_failover"
    assert captured_requests[0].failed_url == "https://cdn-old.example/video-1?sig=secret"
    assert captured_requests[0].status_code == 503
    assert captured_requests[0].current_time == 42.5

    event = hook.events[0]
    assert event.action == "refreshed"
    assert event.reason == "cdn_failover"
    assert event.status_code == 503
    assert event.current_time == 42.5
    assert "secret" not in str(event.model_dump(mode="json"))
