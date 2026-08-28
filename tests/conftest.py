import re
import sys
from pathlib import Path

import pytest
import yaml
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

import app.db.database as database
import app.api.view as main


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
        main.router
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
):
    from datetime import datetime, timezone

    from app.db.database import (
        claim_next_block,
        create_job,
        save_translated_block,
        update_job,
    )

    def factory(
        job_id='test-job',
        status='queued',
        total_blocks=2,
        completed_blocks=0,
    ):
        input_path = (
            tmp_path / 'input.fb2'
        )

        output_path = (
            tmp_path / 'output.fb2'
        )

        paragraphs = '\n'.join(
            f'<p>Block {i}</p>'
            for i in range(total_blocks)
        )

        input_path.write_text(
            f'''<?xml version="1.0" encoding="UTF-8"?>
<FictionBook>
    <body>
        <section>
            {paragraphs}
        </section>
    </body>
</FictionBook>
''',
            encoding='utf-8',
        )

        blocks = [
            {
                'block_index': index,
                'node_index': index,
                'node_kind': 'p',
                'original_text': f'Block {index}',
                'original_hash': f'hash-{index}',
            }
            for index in range(total_blocks)
        ]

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

        # Реально завершаем нужное количество блоков.
        for _ in range(completed_blocks):
            block = claim_next_block(
                job_id
            )

            if block is None:
                break

            save_translated_block(
                block_id=block['id'],
                job_id=job_id,
                translated_text=(
                    f'Translated {block["block_index"]}'
                ),
            )

        # Только после подготовки блоков
        # устанавливаем статус задачи.
        if status != 'queued':
            update_job(
                job_id,
                status=status,
            )

        return job_id

    return factory


def read_test_data_from_yaml(file_path):
    """Читает тестовые данные из YAML."""

    with Path.open(
        file_path,
        encoding="utf-8",
    ) as file:
        return yaml.safe_load(file)


def ids_func(param):
    """Формирует понятное имя параметризованного теста."""

    name = param.get("name", "test")

    parts = [name]

    if "input" in param:
        parts.append(
            f"input={param['input']}"
        )

    if "expected" in param:
        parts.append(
            f"expected={param['expected']}"
        )

    return " | ".join(parts)


def ids_func_num(param):
    """Формирует имя теста в стиле проекта-примера."""

    parts = []

    name = param.get(
        "name",
        "test",
    )

    match = re.findall(
        r"(^[\d.]+)(.+)",
        name,
    )

    if match:
        parts.append(match[0][0])

        expected = param.get(
            "expected",
            {},
        )

        if expected.get("result") is not None:
            parts.append("Correct")
        else:
            parts.append("Incorrect")

        group = param.get("group")

        if group is not None:
            parts.append(group)

        parts.append(
            match[0][1]
        )

    else:
        parts.append(name)

    input_data = param.get(
        "input",
        {},
    )

    for key, value in input_data.items():
        parts.append(
            f"{key}={value}"
        )

    expected = param.get(
        "expected",
        {},
    )

    if expected.get("result") is not None:
        parts.append(
            f"result={expected['result']}"
        )

    if expected.get("error"):
        parts.append("error")

    return " | ".join(parts)


def flatten_tests(tests_dict):
    """Разворачивает группы тестов."""

    flat_tests = []

    for group_name, tests in tests_dict.items():

        for test in tests:

            test_with_group = test.copy()

            test_with_group["group"] = (
                group_name
            )

            flat_tests.append(
                test_with_group
            )

    return flat_tests


def build_test_dict(test_data):
    """Строит категории параметризованных тестов."""

    result = {}

    for category, groups in test_data.items():

        category_tests = []

        for group_name, tests in groups.items():

            for test in tests:

                test_with_group = {
                    **test,
                    "group": group_name,
                }

                category_tests.append(
                    test_with_group
                )

        result[category] = category_tests

    return result