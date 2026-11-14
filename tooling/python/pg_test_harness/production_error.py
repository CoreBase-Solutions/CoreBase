"""TQ-4 — production-style generic 500 semantics (minimal test seam).

The httpx ASGI test transport PROPAGATES unhandled app exceptions to the
caller, so production HTTP 500 behavior can silently escape endpoint
assertions (the gap that let V-01 survive green suites: a read-path crash
looked like a test error, not a failed HTTP contract).

The smallest correct seam: mirror Starlette's production
``ServerErrorMiddleware`` contract in a tiny wrapper app — an unhandled
exception becomes a GENERIC 500 JSON response whose body leaks NO internals
(no SQL, no paths, no class names, no messages). Endpoint tests then assert
real production HTTP semantics, and any future read-path crash (V-01 class)
surfaces as a 500-status assertion failure instead of an escaped exception.

Used by the dual-credential and settings suites; deliberately NOT a testing
framework — it is ~20 lines reusing the production app and Problem shape.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import FastAPI

#: The exact generic problem shape the production app emits for unhandled
#: exceptions (app.py ``unhandled_problem_handler``).
_GENERIC_500_BODY: dict[str, Any] = {
    "type": "about:blank",
    "title": "Internal Server Error",
    "status": 500,
    "detail": "An unexpected error occurred.",
}

SCOPE_RESPONSE_START = "http.response.start"
SCOPE_RESPONSE_BODY = "http.response.body"


async def _send_generic_500(send: Callable[[dict[str, Any]], Awaitable[None]]) -> None:
    await send(
        {
            "type": SCOPE_RESPONSE_START,
            "status": 500,
            "headers": [(b"content-type", b"application/json")],
        }
    )
    import json

    await send(
        {
            "type": SCOPE_RESPONSE_BODY,
            "body": json.dumps(_GENERIC_500_BODY).encode(),
        }
    )


def production_error_app(app: FastAPI) -> FastAPI:
    """Wrap ``app`` so unhandled exceptions become the GENERIC production 500.

    Mirrors ServerErrorMiddleware: in production the server never propagates
    an unhandled exception to the client — it replaces the response with a
    generic 500. This wrapper reproduces exactly that contract for the ASGI
    test transport, WITHOUT touching production code paths.

    Two layers mirror the production pipeline:
    1. unhandled exception  -> generic 500 Problem response;
    2. Starlette's plain-text "Internal Server Error" (emitted when the app
       already started the response) -> replaced with the same generic JSON
       Problem so production semantics are assertable in both situations.
    """

    async def wrapped(scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":  # pragma: no cover - ASGI protocol guard
            await app(scope, receive, send)
            return
        response_started = False
        replaced = False

        async def intercepting_send(message: dict[str, Any]) -> None:
            nonlocal response_started, replaced
            if message["type"] == SCOPE_RESPONSE_START:
                response_started = True
                status = message.get("status")
                content_type = next(
                    (v for k, v in message.get("headers", []) if k.lower() == b"content-type"),
                    b"",
                )
                if status == 500 and content_type.startswith(b"text/plain"):
                    # Starlette fallback 500: normalize to the generic body.
                    message = {
                        "type": SCOPE_RESPONSE_START,
                        "status": 500,
                        "headers": [(b"content-type", b"application/json")],
                    }
                    replaced = True
            elif message["type"] == SCOPE_RESPONSE_BODY and replaced:
                import json

                message = {
                    "type": SCOPE_RESPONSE_BODY,
                    "body": json.dumps(_GENERIC_500_BODY).encode(),
                }
            await send(message)

        try:
            await app(scope, receive, intercepting_send)  # type: ignore[arg-type]
        except Exception:
            # Production semantics: swallow, log-equivalent silence, generic 500.
            await _send_generic_500(send)

    wrapped.__name__ = "production_error_wrapper"
    wrapped.__wrapped__ = app  # type: ignore[attr-defined]
    return wrapped  # type: ignore[return-value]


__all__ = ["production_error_app"]
