from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query
from app.websocket.manager import manager
import logging

logger = logging.getLogger(__name__)

router = APIRouter()


@router.websocket("/ws")
async def ws_endpoint(websocket: WebSocket, user_id: str = Query(..., description="ID пользователя")):
    """
    WebSocket endpoint.
    Клиент подключается как: wss://yourhost/ws?user_id=123

    В production замените user_id query на безопасную авторизацию (jwt/session).
    """

    await manager.connect(websocket, user_id)
    try:
        while True:
            # Ожидаем сообщения от клиента. Если хотите uni-directional, можно убрать чтение и просто sleep/ping.
            data = await websocket.receive_text()
            # Вариа��т: обработать клиентский ping/pong или команды
            logger.debug("WS from %s: %s", user_id, data)
    except WebSocketDisconnect:
        await manager.disconnect(websocket, user_id)
