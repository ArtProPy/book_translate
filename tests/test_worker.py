import asyncio

import pytest


def test_worker_module_has_required_database_functions():

    import app.database as database

    required = [
        'get_job_for_worker',
        'get_block_counts',
        'claim_job_finishing',
        'mark_job_completed',
        'mark_job_failed',
    ]

    missing = [
        name
        for name in required
        if not hasattr(database, name)
    ]

    assert not missing, (
        'В app.database отсутствуют функции: '
        + ', '.join(missing)
    )


@pytest.mark.asyncio
async def test_worker_can_finish_fully_translated_job(
    temp_database,
    create_sample_job,
    monkeypatch,
    tmp_path,
):

    from app.worker import TranslationWorker

    job_id = create_sample_job()

    import app.database as database

    # Сначала вручную полностью переводим блоки.
    while True:

        block = database.claim_next_block(
            job_id
        )

        if block is None:
            break

        database.save_translated_block(
            block_id=block['id'],
            job_id=job_id,
            translated_text=(
                f'Translated {block["block_index"]}'
            ),
        )

    job = database.get_job(
        job_id
    )

    assert (
        job['completed_blocks']
        == job['total_blocks']
    )

    worker = TranslationWorker()

    # Нам здесь не нужен реальный FB2 builder.
    async def fake_finish(*args, **kwargs):
        pass

    # process_job должен сам обнаружить,
    # что pending/processing отсутствуют,
    # и вызвать finish_job.
    #
    # build_translated_fb2 заменяем.
    def fake_build(
        input_path,
        output_path,
        translations,
    ):

        output_path.write_text(
            '<FictionBook/>',
            encoding='utf-8',
        )

    monkeypatch.setattr(
        'app.worker.build_translated_fb2',
        fake_build,
    )

    await worker.process_job(
        job_id=job_id,
        worker_id=1,
    )

    job = database.get_job(
        job_id
    )

    assert job['status'] == 'completed'

    assert (
        job['completed_blocks']
        == job['total_blocks']
    )

    assert (
        tmp_path
        / f'{job_id}_en.fb2'
    ).exists()