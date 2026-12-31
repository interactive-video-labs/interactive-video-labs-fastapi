# interactive-video-labs-fastapi
<p align="center">
  <img src="https://interactive-video-labs.github.io/img/logo.svg" width="200" alt="Interactive Video Labs Logo" />
</p>

<p align="center">
  <a href="https://pypi.org/project/interactive-video-labs-fastapi/">
    <img src="https://img.shields.io/pypi/v/interactive-video-labs-fastapi" alt="PyPI Version" />
  </a>
  <a href="https://pypi.org/project/interactive-video-labs-fastapi/">
    <img src="https://img.shields.io/pypi/l/interactive-video-labs-fastapi" alt="PyPI License" />
  </a>
  <a href="https://pypi.org/project/interactive-video-labs-fastapi/">
    <img src="https://img.shields.io/pypi/dm/interactive-video-labs-fastapi" alt="PyPI Downloads" />
  </a>
  <a href="https://github.com/interactive-video-labs/interactive-video-labs-fastapi/actions/workflows/test.yml">
    <img src="https://github.com/interactive-video-labs/interactive-video-labs-fastapi/actions/workflows/test.yml/badge.svg" alt="Build Status" />
  </a>
  <a href="CODE_OF_CONDUCT.md">
    <img src="https://img.shields.io/badge/code_of_conduct-enforced-blue.svg" alt="Code of Conduct Enforced" />
  </a>
  <a href="SECURITY.md">
    <img src="https://img.shields.io/badge/security-policy-blue.svg" alt="Security Policy" />
  </a>
  <a href="https://github.com/interactive-video-labs/interactive-video-labs-fastapi/stargazers">
    <img src="https://img.shields.io/github/stars/interactive-video-labs/interactive-video-labs-fastapi?style=social" alt="GitHub Stars" />
  </a>
  <a href="https://github.com/interactive-video-labs/interactive-video-labs-fastapi/issues">
    <img src="https://img.shields.io/github/issues/interactive-video-labs/interactive-video-labs-fastapi" alt="Open Issues" />
  </a>
  <a href="https://github.com/interactive-video-labs/interactive-video-labs-fastapi/commits">
    <img src="https://img.shields.io/github/last-commit/interactive-video-labs/interactive-video-labs-fastapi" alt="Last Commit" />
  </a>
</p>

FastAPI adapter for [`interactive-video-labs-core`](https://pypi.org/project/interactive-video-labs-core/).

This package exposes HTTP endpoints for saving interactive-video decisions, restoring session state, and validating node transitions. It uses SQLAlchemy 2.x and request-scoped async database sessions.

The core decision ledger is designed to complement [`@interactive-video-labs/core`](https://github.com/interactive-video-labs/interactive-video-core), the framework-agnostic TypeScript player used by interactive video applications.

The core 0.3.0 live protocol is framework-agnostic. The wrapper does not add HTTP or WebSocket routing for room synchronization; applications can compose the core live event models and helpers with their own FastAPI WebSocket handlers.

---

## Features

- **FastAPI application factory:** Create an app with a configurable async database URL.
- **Decision API:** Persist viewer choices through the core session repository.
- **Session resume API:** Reconstruct the latest node and playback position.
- **Transition validation:** Check whether a choice is allowed for the current node.
- **Short-lived stream tokens:** Mount FastAPI routes for entitlement-checked credential issuance and refresh.
- **Typed request models:** Validate transition requests with Pydantic.
- **Async SQLAlchemy storage:** Use request-scoped async sessions and core SQLAlchemy models.
- **Automatic startup setup:** Create the core database tables in the application lifespan.
- **Framework composition:** Keep decision logic and persistence in the core package while the adapter handles HTTP concerns.
- **Core 0.3 live compatibility:** Use the core protocol models and tally helpers alongside custom FastAPI WebSocket endpoints.

---

## Requirements

- Python 3.10 or newer
- FastAPI 0.115 or newer
- Pydantic 2.x
- SQLAlchemy 2.x
- `interactive-video-labs-core` 0.3.2 or newer

---

## Installation

### Poetry

```bash
poetry add interactive-video-labs-fastapi
```

### pip

```bash
pip install interactive-video-labs-fastapi
```

---

## Quick Start

### 1. Create the FastAPI app

```python
from interactive_video_labs_fastapi import create_app

app = create_app(
    "sqlite+aiosqlite:///./interactive_video.db",
)
```

The default database URL is `sqlite+aiosqlite:///./interactive_video.db`.

### 2. Run the server

```bash
uvicorn interactive_video_labs_fastapi.main:app --reload
```

The application creates the core ORM tables during startup and closes the database engine during shutdown.

### 3. Save a decision

```bash
curl -X POST http://127.0.0.1:8000/decisions \
  -H "Content-Type: application/json" \
  -d '{
    "user_id": "user-123",
    "session_id": "session-456",
    "video_id": "video-789",
    "node_id": "question-1",
    "choice_id": "answer-b",
    "timestamp": 12.5,
    "metadata": {"source": "web"}
  }'
```

Response:

```json
{
  "status": "saved"
}
```

### 4. Resume a session

```bash
curl http://127.0.0.1:8000/sessions/user-123/session-456
```

Example response:

```json
{
  "user_id": "user-123",
  "session_id": "session-456",
  "video_id": "video-789",
  "last_node_id": "question-1",
  "last_timestamp": 12.5,
  "decision_history": [
    {
      "user_id": "user-123",
      "session_id": "session-456",
      "video_id": "video-789",
      "node_id": "question-1",
      "choice_id": "answer-b",
      "timestamp": 12.5,
      "metadata": {
        "source": "web"
      }
    }
  ],
  "updated_at": "2026-11-21T18:13:43Z"
}
```

When no decision exists for the user and session, the endpoint returns `null`.

---

## Stream Token Routes

Mount `create_router()` to add `POST /stream-token` and
`POST /stream-token/refresh` (the final paths include your chosen prefix). The
host supplies an entitlement checker that authenticates the request and loads
the current entitlement, plus a core `AbstractStreamSigner` implementation for
the CDN or storage provider. The client does not send `user_id`; the router
derives it from the checked entitlement.

```python
from fastapi import FastAPI, Request

from interactive_video_labs_fastapi import StreamTokenPayload, create_router
from interactive_video_backend_core.logic import AbstractStreamSigner
from interactive_video_backend_core.models import (
    PlaybackEntitlement,
    StreamCredential,
)


class MyCDNSigner(AbstractStreamSigner):
    async def sign(self, request, expires_at) -> StreamCredential:
        signed_url = await cdn_client.create_signed_url(
            video_id=request.video_id,
            segment_id=request.segment_id,
            expires_at=expires_at,
        )
        return StreamCredential(signed_url=signed_url)


async def verify_lesson_access(
    request: Request,
    payload: StreamTokenPayload,
) -> PlaybackEntitlement:
    user_id = request.state.user_id  # Set by the host application's auth middleware.
    return await load_entitlement(
        user_id=user_id,
        session_id=payload.session_id,
    )


app = FastAPI()
app.include_router(
    create_router(
        stream_signer=MyCDNSigner(),
        entitlement_checker=verify_lesson_access,
        # Optional: audit_hook=token_audit_hook,
    ),
    prefix="/api/ivl",
)
```

The checker must authenticate the viewer and load entitlement state from
trusted server-side data on every call, including refresh. It may raise a
FastAPI `HTTPException` such as `401` when authentication is missing. Inactive,
expired, mismatched, or non-entitled sessions receive `403`; malformed payloads
and TTLs outside 30–900 seconds receive `422`. Signer failures are not hidden.
Implement the core `AbstractStreamTokenAuditHook` to persist successful
`issued` and `refreshed` events; the core audit contract deliberately excludes
the generated credential. Pass its instance to `create_router` with
`audit_hook=...`.

Connect the player's `onStreamTokenExpiring` callback to the refresh route and
return the response JSON (which includes `expiresAt` in epoch ms and optional
`fallbackUrls` serialized with camelCase aliases):

```typescript
const player = new InteractiveVideoPlayer({
  // ...video and player configuration
  protection: {
    expiresAt: initialToken.expiresAt,
    fallbackUrls: initialToken.fallbackUrls,
    onStreamTokenExpiring: async (ctx) => {
      const response = await fetch("/api/ivl/stream-token/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId,
          video_id: videoId,
          segment_id: currentSegmentId,
          ttl_seconds: 300,
          reason: ctx.reason,
          failedUrl: ctx.failedUrl,
          statusCode: ctx.statusCode,
          currentTime: ctx.currentTime,
        }),
      });
      if (!response.ok) {
        throw new Error("Unable to refresh playback credentials");
      }
      return response.json();
    },
  },
});
```

---

## API Endpoints

### `GET /health`

Returns service availability:

```json
{
  "status": "ok"
}
```

### `POST /decisions`

Persists a decision through `SQLAlchemySessionRepository`.

```json
{
  "user_id": "user-123",
  "session_id": "session-456",
  "video_id": "video-789",
  "node_id": "question-1",
  "choice_id": "answer-b",
  "timestamp": 12.5,
  "metadata": {
    "source": "web"
  }
}
```

Returns HTTP `201` with:

```json
{
  "status": "saved"
}
```

### `GET /sessions/{user_id}/{session_id}`

Reconstructs and returns the latest state for a viewing session.

The response includes the latest video, node, playback timestamp, chronological decision history, and latest update time.

### `POST /transitions/validate`

Checks whether a choice is allowed for the current node:

```json
{
  "current_node": "question-1",
  "choice_id": "answer-b",
  "allowed_choices": ["answer-a", "answer-b"]
}
```

Valid response:

```json
{
  "valid": true
}
```

Invalid response:

```json
{
  "valid": false
}
```

---

## Live Session Protocol

Core 0.3.0 provides framework-agnostic live session events and room aggregation helpers. FastAPI applications can validate and dispatch those events in custom WebSocket handlers:

```python
from pydantic import TypeAdapter
from interactive_video_backend_core.live import (
    DecisionSubmittedEvent,
    LiveSessionEvent,
    handle_decision_submitted,
)

event = TypeAdapter(LiveSessionEvent).validate_json(message)

if isinstance(event, DecisionSubmittedEvent):
    updates = await handle_decision_submitted(
        event,
        repository,
        previous_decisions=room_decisions,
    )
    await broadcast(updates.poll_tally.model_dump(mode="json"))
    await broadcast(updates.analytics_updated.model_dump(mode="json"))
```

The protocol uses version `1` and the following discriminator types:

| Event type | Purpose |
| --- | --- |
| `room:state` | Reconnect snapshot |
| `playback:sync` | Shared playback position |
| `cue:triggered` | Cue activation |
| `node:entered` | Node activation |
| `decision:submitted` | Viewer choice submission |
| `poll:tally` | Node choice totals |
| `analytics:updated` | Video decision totals |
| `presence:update` | Viewer join or leave state |

The core live module does not manage WebSocket connections or room ledgers. The host application must handle authentication, room membership, participant state, ledger loading, and broadcasting. Supply `previous_decisions` without the incoming submitted decision.

---

## Custom Application Setup

Use the application factory in a custom ASGI entry point:

```python
from interactive_video_labs_fastapi import create_app

app = create_app(
    "postgresql+asyncpg://user:password@localhost/interactive_video"
)
```

For testing, create an app with an in-memory SQLite database:

```python
from fastapi.testclient import TestClient

from interactive_video_labs_fastapi import create_app

app = create_app("sqlite+aiosqlite:///:memory:")

with TestClient(app) as client:
    response = client.get("/health")
    assert response.status_code == 200
```

Database table creation is designed for this adapter's simple default setup. Use your application's migration tooling for production database deployments.

---

## Request and Response Models

### `TransitionValidationRequest`

| Field | Type | Description |
| --- | --- | --- |
| `current_node` | `str` | Node currently being viewed |
| `choice_id` | `str` | Choice submitted by the viewer |
| `allowed_choices` | `list[str]` | Choices permitted for the current node |

### `TransitionValidationResponse`

| Field | Type | Description |
| --- | --- | --- |
| `valid` | `bool` | Whether the submitted choice is valid |

Decision submissions and session resume responses use the Pydantic models supplied by `interactive-video-labs-core`.

---

## Development

Clone the repository and install the development dependencies:

```bash
git clone https://github.com/interactive-video-labs/interactive-video-labs-fastapi.git
cd interactive-video-labs-fastapi
poetry install
```

Start the development server:

```bash
poetry run uvicorn interactive_video_labs_fastapi.main:app --reload
```

Run the test suite:

```bash
poetry run pytest
```

For setup details and project conventions, see [DEVELOPER.md](DEVELOPER.md).

---

## Project Structure

```text
interactive-video-labs-fastapi/
├── interactive_video_labs_fastapi/
│   ├── __init__.py
│   ├── app.py
│   ├── dependencies.py
│   ├── main.py
│   ├── models.py
│   └── routes.py
├── tests/
│   └── test_api.py
├── pyproject.toml
└── README.md
```

---

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for
development and pull request guidance, and review [DEVELOPER.md](DEVELOPER.md)
and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) before submitting an issue or pull
request.

## Security

To report a suspected vulnerability, follow our [security policy](SECURITY.md).

---

## License

This project is licensed under the [MIT License](LICENSE).
