import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.websocket.manager import manager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["websocket"])


@router.websocket("/ws/board/{board_id}/")
async def board_websocket(websocket: WebSocket, board_id: str):
    room_group = f"board_{board_id}"
    await manager.connect(room_group, websocket)
    try:
        while True:
            data = await websocket.receive_text()
            try:
                parsed = json.loads(data)
                if parsed.get("type") == "ping":
                    await websocket.send_json({"type": "pong", "payload": parsed.get("payload", {})})
            except json.JSONDecodeError:
                pass
    except WebSocketDisconnect:
        manager.disconnect(room_group, websocket)
    except Exception as e:
        logger.exception("WebSocket error")
        manager.disconnect(room_group, websocket)
