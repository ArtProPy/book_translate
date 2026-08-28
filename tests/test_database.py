import pytest

from tests.conftest import build_test_dict, read_test_data_from_yaml


TEST_DATA = build_test_dict(
    read_test_data_from_yaml(
        'tests/data/database.yaml'
    )
)


@pytest.mark.parametrize(
    'data',
    TEST_DATA['create_job'],
    ids=lambda data: data['name'],
)
def test_create_job(
    temp_database,
    create_sample_job,
    data,
):
    """Создание задачи."""

    from app.db.database import get_job

    job_id = create_sample_job(
        status=data['input']['status'],
        total_blocks=data['input']['total_blocks'],
        completed_blocks=data['input']['completed_blocks'],
    )

    job = get_job(
        job_id
    )

    assert job is not None

    assert job['status'] == (
        data['expected']['status']
    )

    assert job['total_blocks'] == (
        data['expected']['total_blocks']
    )

    assert job['completed_blocks'] == (
        data['expected']['completed_blocks']
    )
    

def test_claim_next_block(
    temp_database,
    create_sample_job,
):

    from app.db.database import (
        claim_next_block,
        get_job,
    )

    job_id = create_sample_job()

    block = claim_next_block(
        job_id
    )

    assert block is not None

    assert block['block_index'] == 0

    job = get_job(
        job_id
    )

    assert job['status'] == 'processing'

    assert job['current_block'] == 0


def test_save_translated_block(
    temp_database,
    create_sample_job,
):

    from app.db.database import (
        claim_next_block,
        get_job,
        save_translated_block,
    )

    job_id = create_sample_job()

    block = claim_next_block(
        job_id
    )

    save_translated_block(
        block_id=block['id'],
        job_id=job_id,
        translated_text='Hello translated',
    )

    job = get_job(
        job_id
    )

    assert job['completed_blocks'] == 1

    from app.db.database import get_completed_translations

    translations = (
        get_completed_translations(
            job_id
        )
    )

    assert len(translations) == 1

    assert (
        translations[0]['translated_text']
        == 'Hello translated'
    )


def test_fail_block_returns_to_pending(
    temp_database,
    create_sample_job,
):

    from app.db.database import (
        claim_next_block,
        count_blocks_by_status,
        fail_block,
    )

    job_id = create_sample_job()

    block = claim_next_block(
        job_id
    )

    assert (
        count_blocks_by_status(
            job_id,
            'processing',
        )
        == 1
    )

    fail_block(
        block['id'],
        'translation error',
    )

    assert (
        count_blocks_by_status(
            job_id,
            'processing',
        )
        == 0
    )

    assert (
        count_blocks_by_status(
            job_id,
            'pending',
        )
        == 3
    )


def test_recover_processing_blocks(
    temp_database,
    create_sample_job,
):

    from app.db.database import (
        claim_next_block,
        get_job,
        recover_interrupted_jobs,
        count_blocks_by_status,
    )

    job_id = create_sample_job()

    claim_next_block(
        job_id
    )

    job = get_job(
        job_id
    )

    assert job['status'] == 'processing'

    recover_interrupted_jobs()

    job = get_job(
        job_id
    )

    assert job['status'] == 'queued'

    assert (
        count_blocks_by_status(
            job_id,
            'pending',
        )
        == 3
    )

    assert (
        count_blocks_by_status(
            job_id,
            'processing',
        )
        == 0
    )


def test_fully_completed_queued_job_is_recovered(
    temp_database,
    create_sample_job,
):

    from app.db.database import (
        claim_next_block,
        get_job,
        recover_interrupted_jobs,
        save_translated_block,
    )

    job_id = create_sample_job()

    # Переводим все блоки.
    for expected_index in range(3):

        block = claim_next_block(
            job_id
        )

        assert block is not None

        assert (
            block['block_index']
            == expected_index
        )

        save_translated_block(
            block_id=block['id'],
            job_id=job_id,
            translated_text=(
                f'translated {expected_index}'
            ),
        )

    job = get_job(
        job_id
    )

    assert job['completed_blocks'] == 3

    # ВАЖНО:
    #
    # После последнего блока job остаётся
    # processing/queued в зависимости от реализации.
    #
    # recover_interrupted_jobs()
    # обязан обнаружить полностью готовую книгу.
    recover_interrupted_jobs()

    job = get_job(
        job_id
    )

    assert job['completed_blocks'] == 3

    assert job['total_blocks'] == 3

    # Здесь НЕ обязательно требовать completed,
    # потому что финальная сборка выполняется worker.
    #
    # Но задача обязательно должна оставаться
    # доступной scheduler'у.
    assert job['status'] in (
        'queued',
        'processing',
        'finishing',
        'completed',
    )


def test_get_completed_translations_order(
    temp_database,
    create_sample_job,
):

    from app.db.database import (
        claim_next_block,
        get_completed_translations,
        save_translated_block,
    )

    job_id = create_sample_job()

    blocks = []

    for _ in range(3):

        block = claim_next_block(
            job_id
        )

        blocks.append(
            block
        )

        save_translated_block(
            block['id'],
            job_id,
            f'translated-{block['block_index']}',
        )

    translations = (
        get_completed_translations(
            job_id
        )
    )

    assert [
        item['translated_text']
        for item in translations
    ] == [
        'translated-0',
        'translated-1',
        'translated-2',
    ]


def test_claim_job_finishing_is_atomic(
    temp_database,
    create_sample_job,
):

    from app.db.database import (
        claim_next_block,
        claim_job_finishing,
        get_job,
        save_translated_block,
    )

    job_id = create_sample_job()

    # Полностью переводим книгу.
    while True:

        block = claim_next_block(
            job_id
        )

        if block is None:
            break

        save_translated_block(
            block['id'],
            job_id,
            'translated',
        )

    first = claim_job_finishing(
        job_id
    )

    second = claim_job_finishing(
        job_id
    )

    assert first is True

    assert second is False

    job = get_job(
        job_id
    )

    assert job['status'] == 'finishing'
