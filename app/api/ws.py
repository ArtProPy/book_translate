from typing import List
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from app.db.database import get_jobs

router = APIRouter()


class ConnectionManager:
    def __init__(self):
        self.active: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active.append(websocket)

    def disconnect(self, websocket: WebSocket):
        try:
            self.active.remove(websocket)
        except ValueError:
            pass

    async def send(self, websocket: WebSocket, message):
        await websocket.send_json(message)

    async def broadcast(self, message):
        # send to copy of list to avoid mutation during iteration
        for ws in list(self.active):
            try:
                await ws.send_json(message)
            except Exception:
                try:
                    await ws.close()
                except Exception:
                    pass
                self.disconnect(ws)


# Single manager instance for history clients
history_manager = ConnectionManager()


@router.websocket('/ws/history')
async def history_ws(websocket: WebSocket):
    """WebSocket endpoint for real-time history updates.

    On connect: sends a snapshot {type: 'snapshot', data: [...]}
    Then keeps the connection open and listens for pings (clients may send any message).
    """
    await history_manager.connect(websocket)

    try:
        # Send initial snapshot
        try:
            jobs = get_jobs()
        except Exception:
            jobs = []

        await history_manager.send(websocket, {"type": "snapshot", "data": jobs})

        # Keep connection open; optionally handle incoming messages
        while True:
            await websocket.receive_text()

    except WebSocketDisconnect:
        history_manager.disconnect(websocket)
    except Exception:
        history_manager.disconnect(websocket)
