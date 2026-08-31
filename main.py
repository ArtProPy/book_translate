import asyncio
import re
import socket
import subprocess

from conf.logger import logging

import uvicorn


def get_local_ip() -> str:
    """Возвращает локальный IP-адрес устройства."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        # Подключение здесь логическое — реальные данные не отправляются.
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]


async def main():
    port = 8000
    # Получаем IP-адрес компьютера в локальной сети.
    ip = get_local_ip()

    # Выводим адрес, по которому другие устройства WLAN
    # смогут обратиться к FastAPI.
    logging.info(
        f'Starting application: '
        f'ip4={ip} '
        f'url=http://{ip}:{port} '
        f'host=0.0.0.0, port=8003'
    )

    # Настраиваем Uvicorn.
    config = uvicorn.Config(
        'conf.urls:app_routers',
        host='0.0.0.0',
        port=port,
        log_level='info',
        reload=False,
    )

    # Создаём сервер.
    server = uvicorn.Server(config)

    # Запускаем FastAPI.
    await server.serve()

if __name__ == '__main__':
    asyncio.run(main())
