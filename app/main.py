import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import (
    FastAPI,
    File,
    HTTPException,
    UploadFile,
)

from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    Response,
)

from fastapi.staticfiles import StaticFiles

from lxml import etree

from starlette.requests import Request
from starlette.templating import Jinja2Templates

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

from app.reader import (
    build_reader_html,
    local_name,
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


templates = Jinja2Templates(
    directory=str(
        TEMPLATES_DIR
    )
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


# ---------------------------------------------------------
# Lifespan
# ---------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):

    init_database()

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
    version='0.4.0',
    lifespan=lifespan,
)


app.mount(
    '/static',
    StaticFiles(
        directory=BASE_DIR / 'static'
    ),
    name='static',
)


# ---------------------------------------------------------
# Index
# ---------------------------------------------------------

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


# ---------------------------------------------------------
# History page
# ---------------------------------------------------------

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


# ---------------------------------------------------------
# Translate
# ---------------------------------------------------------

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

    job_id = (
        uuid.uuid4().hex
    )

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

                output.write(
                    chunk
                )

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

        logging.exception(
            'FB2 processing error'
        )

        raise HTTPException(
            status_code=500,
            detail=f'Ошибка FB2: {exc}',
        )


# ---------------------------------------------------------
# Job status
# ---------------------------------------------------------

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

        'status': job[
            'status'
        ],

        'total_blocks': total,

        'completed_blocks': completed,

        'current_block': job[
            'current_block'
        ],

        'progress': progress,

        'error': job[
            'error'
        ],

        'created_at': job[
            'created_at'
        ],

        'updated_at': job[
            'updated_at'
        ],

        'download_url': (
            f'/jobs/{job_id}/download'
            if job['status']
            == 'completed'
            else None
        ),
    }


# ---------------------------------------------------------
# Pause
# ---------------------------------------------------------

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


# ---------------------------------------------------------
# Resume
# ---------------------------------------------------------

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


# ---------------------------------------------------------
# Retry
# ---------------------------------------------------------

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


# ---------------------------------------------------------
# Download
# ---------------------------------------------------------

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


# ---------------------------------------------------------
# History API
# ---------------------------------------------------------

@app.get(
    '/api/history'
)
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

                'error': job[
                    'error'
                ],

                'original_reader_url': (
                    f'/reader/'
                    f'{job["id"]}/'
                    f'original'
                ),

                'translated_reader_url': (
                    f'/reader/'
                    f'{job["id"]}/'
                    f'translated'
                    if job['status']
                    == 'completed'
                    else None
                ),

                'download_url': (
                    f'/jobs/'
                    f'{job["id"]}/'
                    f'download'
                    if job['status']
                    == 'completed'
                    else None
                ),
            }
        )

    return result


# ---------------------------------------------------------
# Reader
# ---------------------------------------------------------

@app.get(
    "/reader/{job_id}/{book_type}",
    response_class=HTMLResponse,
)
async def reader(
    request: Request,
    job_id: str,
    book_type: str,
):

    job = get_job(
        job_id
    )

    if job is None:

        raise HTTPException(
            status_code=404,
            detail="Задача не найдена.",
        )

    if book_type == "original":

        book_path = Path(
            job["input_path"]
        )

        title = (
            f'Оригинал — '
            f'{job["original_filename"]}'
        )

    elif book_type == "translated":

        if job["status"] != "completed":

            raise HTTPException(
                status_code=400,
                detail=(
                    "Перевод ещё не завершён."
                ),
            )

        book_path = Path(
            job["output_path"]
        )

        title = (
            f'Перевод — '
            f'{job["original_filename"]}'
        )

    else:

        raise HTTPException(
            status_code=400,
            detail="Неизвестный тип книги.",
        )

    if not book_path.exists():

        raise HTTPException(
            status_code=404,
            detail="Файл книги не найден.",
        )

    try:

        body = build_reader_html(
            path=book_path,
            job_id=job_id,
            title=title,
            book_type=book_type,
        )

        return templates.TemplateResponse(
            request=request,
            name="reader.html",
            context={
                "title": title,
                "body": body,
                "job_id": job_id,
                "book_type": book_type,
            },
        )

    except Exception as exc:

        logging.exception(
            "Reader error for job %s",
            job_id,
        )

        raise HTTPException(
            status_code=500,
            detail=(
                f"Ошибка чтения FB2: {exc}"
            ),
        )


# ---------------------------------------------------------
# Reader image
# ---------------------------------------------------------

@app.get(
    '/reader/{job_id}/{book_type}/image/{image_id}'
)
async def reader_image(
    job_id: str,
    book_type: str,
    image_id: str,
):

    job = get_job(
        job_id
    )

    if job is None:

        raise HTTPException(
            status_code=404,
            detail='Задача не найдена.',
        )

    if book_type == 'original':

        book_path = Path(
            job['input_path']
        )

    elif book_type == 'translated':

        if job['status'] != 'completed':

            raise HTTPException(
                status_code=400,
                detail=(
                    'Перевод ещё не завершён.'
                ),
            )

        book_path = Path(
            job['output_path']
        )

    else:

        raise HTTPException(
            status_code=400,
            detail='Неизвестный тип книги.',
        )

    if not book_path.exists():

        raise HTTPException(
            status_code=404,
            detail='FB2 файл не найден.',
        )

    try:

        parser = etree.XMLParser(
            remove_blank_text=False,
            recover=False,
            resolve_entities=False,
        )

        tree = etree.parse(
            str(book_path),
            parser,
        )

        root = tree.getroot()

        import base64

        for element in root.iter():

            if local_name(element) != 'binary':
                continue

            if element.get('id') != image_id:
                continue

            content_type = (
                element.get(
                    'content-type'
                )
                or 'application/octet-stream'
            )

            raw = base64.b64decode(
                "".join(
                    element.text or ""
                )
            )

            return Response(
                content=raw,
                media_type=content_type,
            )

    except Exception:

        logging.exception(
            'Failed to load FB2 image'
        )

        raise HTTPException(
            status_code=500,
            detail=(
                'Ошибка загрузки изображения.'
            ),
        )

    raise HTTPException(
        status_code=404,
        detail='Изображение не найдено.',
    )


# ---------------------------------------------------------
# Run
# ---------------------------------------------------------

if __name__ == '__main__':

    import uvicorn

    uvicorn.run(
        'app.main:app',
        host='0.0.0.0',
        port=8003,
        log_level='debug',
        reload=False,
    )
