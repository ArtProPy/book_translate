from app.api.view import router as api_router
from app.api.ws import router as ws_router
from conf.base_urls import base_routers

app_routers = base_routers

# Подключаем API и WebSocket роуты
app_routers.include_router(api_router)
app_routers.include_router(ws_router)
