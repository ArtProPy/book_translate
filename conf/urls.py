from app.api.view import router
from conf.base_urls import base_routers

app_routers = base_routers

# Объединение частей программы в одно целое
# # Подключение пользователей
app_routers.include_router(router)
