import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import uvicorn
from fastapi import (
    FastAPI,
    File,
    HTTPException,
    UploadFile,
)

from fastapi.responses import (
    FileResponse,
    HTMLResponse,
)

from app.database import (
    create_job,
    get_job,
    get_jobs,
    init_database,
    recover_interrupted_jobs,
    update_job,
)

from app.fb2 import (
    collect_blocks,
    parse_fb2,
)

from app.worker import (
    TranslationWorker,
)


BASE_DIR = (
    Path(__file__)
    .resolve()
    .parent.parent
)

UPLOAD_DIR = (
    BASE_DIR / 'uploads'
)

OUTPUT_DIR = (
    BASE_DIR / 'output'
)

TEMPLATES_DIR = (
    BASE_DIR / 'templates'
)

LOG_DIR = (
    BASE_DIR / 'logs'
)


for directory in (
    UPLOAD_DIR,
    OUTPUT_DIR,
    LOG_DIR,
):

    directory.mkdir(
        exist_ok=True
    )


logging.basicConfig(
    level=logging.INFO,
    format=(
        '%(asctime)s | '
        '%(levelname)s | '
        '%(name)s | '
        '%(message)s'
    ),
)


worker = TranslationWorker()


@asynccontextmanager
async def lifespan(app: FastAPI):

    init_database()

    # Если процесс умер во время перевода,
    # незавершённые блоки снова становятся pending.
    recover_interrupted_jobs()

    logging.info(
        'Database initialized'
    )

    await worker.start()

    logging.info(
        'Translation system started'
    )

    yield

    logging.info(
        'Application shutdown'
    )

    await worker.stop()


app = FastAPI(
    title='FB2 Translator',
    version='3.0.0',
    lifespan=lifespan,
)


@app.get(
    '/',
    response_class=HTMLResponse,
)
async def index():

    return (
        TEMPLATES_DIR
        / 'index.html'
    ).read_text(
        encoding='utf-8'
    )


@app.get(
    '/history',
    response_class=HTMLResponse,
)
async def history_page():

    return (
        TEMPLATES_DIR
        / 'history.html'
    ).read_text(
        encoding='utf-8'
    )


@app.post('/translate')
async def translate(
    file: UploadFile = File(...),
):

    if not file.filename:

        raise HTTPException(
            status_code=400,
            detail='Файл не выбран.',
        )

    if not file.filename.lower().endswith(
        '.fb2'
    ):

        raise HTTPException(
            status_code=400,
            detail='Разрешены только FB2 файлы.',
        )

    job_id = uuid.uuid4().hex

    original_name = Path(
        file.filename
    ).stem

    input_path = (
        UPLOAD_DIR
        / f'{job_id}.fb2'
    )

    output_path = (
        OUTPUT_DIR
        / f'{original_name}_en_{job_id[:8]}.fb2'
    )

    try:

        with input_path.open(
            'wb'
        ) as output:

            while True:

                chunk = await file.read(
                    1024 * 1024
                )

                if not chunk:
                    break

                output.write(chunk)

        tree = parse_fb2(
            input_path
        )

        blocks = collect_blocks(
            tree
        )

        if not blocks:

            input_path.unlink(
                missing_ok=True
            )

            raise HTTPException(
                status_code=400,
                detail=(
                    'В FB2 не найден '
                    'текст для перевода.'
                ),
            )

        now = datetime.now(
            timezone.utc
        ).isoformat()

        create_job(
            job_id=job_id,
            original_filename=file.filename,
            input_path=str(
                input_path
            ),
            output_path=str(
                output_path
            ),
            blocks=blocks,
            created_at=now,
        )

        return {
            'job_id': job_id,
            'status': 'queued',
            'total_blocks': len(
                blocks
            ),
        }

    except HTTPException:
        raise

    except Exception as exc:

        input_path.unlink(
            missing_ok=True
        )

        raise HTTPException(
            status_code=500,
            detail=f'Ошибка FB2: {exc}',
        )


@app.get(
    '/jobs/{job_id}'
)
async def job_status(
    job_id: str,
):

    job = get_job(
        job_id
    )

    if job is None:

        raise HTTPException(
            status_code=404,
            detail='Задача не найдена.',
        )

    total = (
        job['total_blocks']
        or 0
    )

    completed = (
        job['completed_blocks']
        or 0
    )

    progress = 0

    if total:

        progress = round(
            completed
            / total
            * 100,
            2,
        )

    return {
        'id': job['id'],
        'filename': job[
            'original_filename'
        ],
        'status': job['status'],
        'total_blocks': total,
        'completed_blocks': completed,
        'current_block': job[
            'current_block'
        ],
        'progress': progress,
        'error': job['error'],
        'download_url': (
            f'/jobs/{job_id}/download'
            if job['status']
            == 'completed'
            else None
        ),
    }


@app.post(
    '/jobs/{job_id}/pause'
)
async def pause_job(
    job_id: str,
):

    job = get_job(
        job_id
    )

    if job is None:

        raise HTTPException(
            status_code=404,
            detail='Задача не найдена.',
        )

    if job['status'] not in (
        'queued',
        'processing',
    ):

        raise HTTPException(
            status_code=400,
            detail=(
                'Эту задачу нельзя остановить.'
            ),
        )

    update_job(
        job_id,
        status='paused',
    )

    return {
        'status': 'paused'
    }


@app.post(
    '/jobs/{job_id}/resume'
)
async def resume_job(
    job_id: str,
):

    job = get_job(
        job_id
    )

    if job is None:

        raise HTTPException(
            status_code=404,
            detail='Задача не найдена.',
        )

    if job['status'] != 'paused':

        raise HTTPException(
            status_code=400,
            detail=(
                'Задача не находится '
                'на паузе.'
            ),
        )

    update_job(
        job_id,
        status='queued',
        error=None,
    )

    return {
        'status': 'queued'
    }


@app.post(
    '/jobs/{job_id}/retry'
)
async def retry_job(
    job_id: str,
):

    job = get_job(
        job_id
    )

    if job is None:

        raise HTTPException(
            status_code=404,
            detail='Задача не найдена.',
        )

    if job['status'] != 'failed':

        raise HTTPException(
            status_code=400,
            detail=(
                'Повторить можно только '
                'завершившуюся с ошибкой задачу.'
            ),
        )

    update_job(
        job_id,
        status='queued',
        error=None,
    )

    return {
        'status': 'queued'
    }


@app.get(
    '/jobs/{job_id}/download'
)
async def download(
    job_id: str,
):

    job = get_job(
        job_id
    )

    if job is None:

        raise HTTPException(
            status_code=404,
            detail='Задача не найдена.',
        )

    if job['status'] != 'completed':

        raise HTTPException(
            status_code=400,
            detail=(
                'Перевод ещё не завершён.'
            ),
        )

    output_path = Path(
        job['output_path']
    )

    if not output_path.exists():

        raise HTTPException(
            status_code=404,
            detail='Файл не найден.',
        )

    filename = (
        Path(
            job['original_filename']
        ).stem
        + '_en.fb2'
    )

    return FileResponse(
        path=output_path,
        filename=filename,
        media_type=(
            'application/x-fictionbook'
        ),
    )


@app.get('/api/history')
async def history():

    jobs = get_jobs(
        limit=100
    )

    result = []

    for job in jobs:

        total = (
            job['total_blocks']
            or 0
        )

        completed = (
            job['completed_blocks']
            or 0
        )

        progress = (
            round(
                completed
                / total
                * 100,
                2,
            )
            if total
            else 0
        )

        result.append(
            {
                'id': job['id'],

                'filename': job[
                    'original_filename'
                ],

                'status': job[
                    'status'
                ],

                'total_blocks': total,

                'completed_blocks': completed,

                'progress': progress,

                'created_at': job[
                    'created_at'
                ],

                'updated_at': job[
                    'updated_at'
                ],

                'download_url': (
                    f'/jobs/{job['id']}/download'
                    if job['status']
                    == 'completed'
                    else None
                ),
            }
        )

    return result

if __name__ == '__main__':
    import uvicorn

    uvicorn.run(
        'app.main:app',
        host='0.0.0.0',
        port=8001,
        log_level='debug',
        reload=False,
    )
