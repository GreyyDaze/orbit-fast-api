import logging
import uuid
from collections import defaultdict

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    def __init__(self):
        self.active_connections: dict[str, list[WebSocket]] = defaultdict(list)

    async def connect(self, board_id: str, websocket: WebSocket):
        await websocket.accept()
        self.active_connections[board_id].append(websocket)
        logger.info("WS CONNECT: board_id=%s", board_id)

    def disconnect(self, board_id: str, websocket: WebSocket):
        self.active_connections[board_id].remove(websocket)
        if not self.active_connections[board_id]:
            del self.active_connections[board_id]
        logger.info("WS DISCONNECT: board_id=%s", board_id)

    async def broadcast_to_board(self, board_id: str, message: dict):
        disconnected = []
        for connection in self.active_connections.get(board_id, []):
            try:
                await connection.send_json(message)
            except Exception:
                disconnected.append(connection)
        for conn in disconnected:
            self.active_connections[board_id].remove(conn)

    async def broadcast(self, board_id: str, message_type: str, payload: dict):
        def stringify(obj):
            if isinstance(obj, dict):
                return {k: stringify(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [stringify(item) for item in obj]
            if isinstance(obj, uuid.UUID):
                return str(obj)
            return obj

        safe_payload = stringify(payload)
        await self.broadcast_to_board(
            f"board_{board_id}",
            {"type": message_type, "payload": safe_payload},
        )


manager = ConnectionManager()
