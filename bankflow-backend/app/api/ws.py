import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.db import SessionLocal
from app.core.security import decode_token
from app.models import User
from app.services.realtime import hub

router = APIRouter()
log = logging.getLogger("bankflow.ws")

AUTH_REJECTED = 4401  # the frontend treats this close code as "do not retry"


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    # The frontend passes the JWT as ?token=. Accept first so the 4401 close code reaches the client.
    await ws.accept()
    token = ws.query_params.get("token")
    claims = decode_token(token) if token else None
    user = None
    if claims and claims.get("sub"):
        async with SessionLocal() as session:
            user = await session.get(User, claims["sub"])
    if user is None or not user.is_active:
        await ws.close(code=AUTH_REJECTED, reason="invalid token")
        return

    await hub.register(ws)
    try:
        while True:
            text = await ws.receive_text()  # clients only need to keep the socket alive
            if text == "ping":
                await ws.send_text("pong")
    except WebSocketDisconnect:
        pass
    finally:
        hub.unregister(ws)
