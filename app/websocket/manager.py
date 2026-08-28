import asyncio
import json
from typing import Dict, Set
from fastapi import WebSocket
import logging

logger = logging.getLogger(__name__)


class ConnectionManager:
    """
    Управляет WebSocket соединениями по user_id.
    Для каждого user_id хранится множество активных WebSocket-объектов.
    """
    def __init__(self):
        self.active_connections: Dict[str, Set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket, user_id: str):
        await websocket.accept()
        async with self._lock:
            conns = self.active_connections.setdefault(user_id, set())
            conns.add(websocket)
        logger.debug("WebSocket connected: user_id=%s total_connections=%d", user_id, len(self.active_connections.get(user_id, ())))

    async def disconnect(self, websocket: WebSocket, user_id: str):
        async with self._lock:
            conns = self.active_connections.get(user_id)
            if conns and websocket in conns:
                conns.remove(websocket)
                if not conns:
                    del self.active_connections[user_id]
        logger.debug("WebSocket disconnected: user_id=%s", user_id)

    async def send_personal_message(self, message: dict, user_id: str):
        """
        Отправляет сообщение только указанному user_id (всем его вкладкам).
        """
        payload = json.dumps(message, ensure_ascii=False)
        # snapshot to avoid concurrent modification
        async with self._lock:
            conns = set(self.active_connections.get(user_id, set()))
        for ws in conns:
            try:
                await ws.send_text(payload)
            except Exception as exc:
                logger.exception("Failed to send WS message to %s: %s", user_id, exc)

    async def broadcast(self, message: dict):
        """
        Отправляет сообщение всем подключенным пользователям.
        """
        payload = json.dumps(message, ensure_ascii=False)
        async with self._lock:
            all_conns = [ws for conns in self.active_connections.values() for ws in conns]
        for ws in all_conns:
            try:
                await ws.send_text(payload)
            except Exception:
                # игнорируем ошибки отправки на отдельных соединениях
                pass


# Синглтон-менеджер, импортируйте manager везде
manager = ConnectionManager()
