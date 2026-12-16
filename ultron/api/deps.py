# Copyright (c) ModelScope Contributors. All rights reserved.
from typing import Optional

from fastapi import HTTPException, Request
from posthog import identify_context

from ultron import server_state


def identify_request_user(user: dict, set_person_properties: bool = False) -> None:
    """Bind the user's stable id to the current PostHog request context.

    PosthogASGIMiddleware opens a context per request; identifying it makes
    every event and captured exception in the request carry this user.
    Analytics must never break the request, so failures are swallowed.
    """
    try:
        distinct_id = str(user["id"])
        identify_context(distinct_id)
        client = server_state.posthog_client
        if set_person_properties and client:
            client.set(
                distinct_id=distinct_id,
                properties={
                    "username": user["username"],
                    "created_at": str(user["created_at"]),
                },
            )
    except Exception:
        pass


def capture_event(event: str, properties: Optional[dict] = None) -> None:
    """Capture a PostHog event, attributed to the request context's user.

    In unauthenticated routes there is no identified user, so the event is
    personless. Analytics must never break the request.
    """
    client = server_state.posthog_client
    if not client:
        return
    try:
        client.capture(event, properties=properties)
    except Exception:
        pass


async def get_current_user(request: Request) -> dict:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=401, detail="Missing or invalid Authorization header"
        )
    token = auth_header[7:]
    auth = server_state.auth_service
    u = server_state.ultron
    if auth is None or u is None:
        raise HTTPException(status_code=500, detail="Server not initialized")
    try:
        username = auth.decode_token(token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user = u.db.get_user_by_username(username)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    identify_request_user(user)
    return user
