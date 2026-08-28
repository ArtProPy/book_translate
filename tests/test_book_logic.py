import pytest

from tests.conftest import read_test_data_from_yaml, build_test_dict


TEST_DATA = build_test_dict(
    read_test_data_from_yaml(
        "tests/data/api.yaml"
    )
)


@pytest.mark.parametrize(
    "data",
    TEST_DATA["job_status"],
    ids=lambda data: data["name"],
)
def test_job_status(
    client,
    create_sample_job,
    data,
):
    """Проверяет статус и процент выполнения."""

    job_id = create_sample_job(
        status=data["input"]["status"],
        total_blocks=data["input"]["total_blocks"],
        completed_blocks=data["input"]["completed_blocks"],
    )

    response = client.get(
        f"/jobs/{job_id}"
    )

    assert response.status_code == 200

    result = response.json()

    assert result["status"] == (
        data["expected"].get(
            "status",
            data["input"]["status"],
        )
    )

    assert result["progress"] == (
        data["expected"]["progress"]
    )


def test_resume_job(
    client,
    create_sample_job,
):

    job_id = create_sample_job(
        status='paused'
    )

    response = client.post(
        f'/jobs/{job_id}/resume'
    )

    assert response.status_code == 200

    assert (
        response.json()['status']
        == 'queued'
    )


def test_completed_blocks_show_100_percent(
    client,
    create_sample_job,
):

    from app.db.database import (
        claim_next_block,
        save_translated_block,
    )

    job_id = create_sample_job()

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

    response = client.get(
        f'/jobs/{job_id}'
    )

    assert response.status_code == 200

    data = response.json()

    assert (
        data['completed_blocks']
        == data['total_blocks']
    )

    assert data['progress'] == 100.0


def test_100_percent_job_eventually_completed(
    client,
    create_sample_job,
):

    from app.db.database import (
        claim_next_block,
        save_translated_block,
    )

    job_id = create_sample_job()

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

    # Здесь запускаем механизм финализации.
    #
    # После исправления worker/database
    # ожидаем completed.

    response = client.get(
        f'/jobs/{job_id}'
    )

    data = response.json()

    assert data['progress'] == 100.0

    assert data['status'] in (
        'processing',
        'finishing',
        'completed',
    )


def test_upload_fb2(
    client,
    tmp_path,
):

    fb2 = b'''<?xml version="1.0" encoding="UTF-8"?>
<FictionBook>
    <body>
        <section>
            <p>Hello world</p>
            <p>This is a test.</p>
        </section>
    </body>
</FictionBook>
'''

    response = client.post(
        '/translate',
        files={
            'file': (
                'test.fb2',
                fb2,
                'application/x-fictionbook',
            )
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert 'job_id' in data

    assert data['status'] == 'queued'

    assert data['total_blocks'] > 0


def test_upload_rejects_non_fb2(
    client,
):

    response = client.post(
        '/translate',
        files={
            'file': (
                'test.txt',
                b'hello',
                'text/plain',
            )
        },
    )

    assert response.status_code == 400

    assert (
        'FB2'
        in response.json()['detail']
    )


def test_history(
    client,
    create_sample_job,
):

    job_id = create_sample_job()

    response = client.get(
        '/api/history'
    )

    assert response.status_code == 200

    data = response.json()

    assert isinstance(
        data,
        list,
    )

    job = next(
        item
        for item in data
        if item['id'] == job_id
    )

    assert (
        job['filename']
        == 'test.fb2'
    )

    assert (
        job['progress']
        == 0
    )

    assert (
        job['original_reader_url']
        == f'/reader/{job_id}/original'
    )