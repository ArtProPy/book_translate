import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


# ---------------------------------------------------------
# Project root
# ---------------------------------------------------------

PROJECT_ROOT = (
    Path(__file__)
    .resolve()
    .parent.parent
)

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(
        0,
        str(PROJECT_ROOT),
    )


# ---------------------------------------------------------
# Imports AFTER sys.path setup
# ---------------------------------------------------------

import app.database as database
import app.main as main


# ---------------------------------------------------------
# Temporary database
# ---------------------------------------------------------

@pytest.fixture
def temp_database(
    tmp_path,
    monkeypatch,
):
    """
    Полностью изолированная SQLite БД
    для каждого теста.
    """

    database_path = (
        tmp_path / 'jobs.db'
    )

    monkeypatch.setattr(
        database,
        'DATABASE_PATH',
        database_path,
    )

    database.init_database()

    return database_path


# ---------------------------------------------------------
# FastAPI client
# ---------------------------------------------------------

@pytest.fixture
def client(
    temp_database,
    monkeypatch,
):
    """
    TestClient без запуска настоящего
    translation worker.
    """

    # В тестах API нам не нужен реальный worker.
    # Иначе TestClient будет запускать lifespan,
    # а worker начнёт настоящие переводы.

    class DummyWorker:

        async def start(self):
            pass

        async def stop(self):
            pass

    monkeypatch.setattr(
        main,
        'worker',
        DummyWorker(),
    )

    with TestClient(
        main.app
    ) as test_client:

        yield test_client


# ---------------------------------------------------------
# Sample blocks
# ---------------------------------------------------------

@pytest.fixture
def sample_blocks():

    return [
        {
            'block_index': 0,
            'node_index': 0,
            'node_kind': 'p',
            'original_text': 'Hello',
            'original_hash': 'hash-0',
        },
        {
            'block_index': 1,
            'node_index': 1,
            'node_kind': 'p',
            'original_text': 'World',
            'original_hash': 'hash-1',
        },
        {
            'block_index': 2,
            'node_index': 2,
            'node_kind': 'p',
            'original_text': 'Test',
            'original_hash': 'hash-2',
        },
    ]


# ---------------------------------------------------------
# Sample job
# ---------------------------------------------------------
@pytest.fixture
def create_sample_job(
    temp_database,
    tmp_path,
    sample_blocks,
):
    from app.database import create_job

    def factory(
        job_id='test-job',
        status='queued',
        blocks=None,
    ):
        if blocks is None:
            blocks = sample_blocks

        input_path = (
            tmp_path / 'input.fb2'
        )

        output_path = (
            tmp_path / 'output.fb2'
        )

        input_path.write_text(
            '''<?xml version="1.0" encoding="UTF-8"?>
<FictionBook>
    <body>
        <section>
            <p>Hello</p>
            <p>World</p>
        </section>
    </body>
</FictionBook>
''',
            encoding='utf-8',
        )

        now = datetime.now(
            timezone.utc
        ).isoformat()

        create_job(
            job_id=job_id,
            original_filename='test.fb2',
            input_path=str(input_path),
            output_path=str(output_path),
            blocks=blocks,
            created_at=now,
        )

        if status != 'queued':
            from app.database import update_job

            update_job(
                job_id,
                status=status,
            )

        return job_id

    return factory