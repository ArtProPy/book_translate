from unittest.mock import AsyncMock

import pytest

from conf import base_urls


@pytest.mark.asyncio
async def test_lifespan_starts_configured_workers(
    monkeypatch,
):
    """Проверяет запуск worker (и lifespan) при старте приложения."""

    mock_worker = type(
        'MockWorker',
        (),
        {
            'start': AsyncMock(),
            'stop': AsyncMock(),
        },
    )()

    monkeypatch.setattr(
        base_urls,
        'worker',
        mock_worker,
    )

    monkeypatch.setattr(
        base_urls,
        'init_database',
        lambda: None,
    )

    monkeypatch.setattr(
        base_urls,
        'recover_interrupted_jobs',
        lambda: None,
    )

    async with base_urls.base_routers.router.lifespan_context(
        base_urls.base_routers
    ):

        mock_worker.start.assert_awaited_once()

    mock_worker.stop.assert_awaited_once()
