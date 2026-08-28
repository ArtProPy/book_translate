from conf.logger import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import (
    File,
    HTTPException,
    UploadFile,
    APIRouter,
)

from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    Response,
)

from lxml import etree

from starlette.requests import Request
from starlette.templating import Jinja2Templates

from app.db.database import (
    create_job,
    get_job,
    get_jobs,
    update_job,
)

from app.parser.fb2 import (
    collect_blocks,
    parse_fb2,
)

from app.parser.reader import (
    build_reader_html,
    local_name,
)

from conf.setting import (
    TEMPLATES_DIR,
    UPLOAD_DIR,
    OUTPUT_DIR,
)


templates = Jinja2Templates(
    directory=str(
        TEMPLATES_DIR
    )
)


router = APIRouter()


# ---------------------------------------------------------
# Index
# ---------------------------------------------------------

@router.get(
    '/',
    response_class=HTMLResponse,
)
async def index():
    '''Возвращает главную страницу приложения.'''

    logging.debug(
        'Opening index page'
    )

    return (
        TEMPLATES_DIR
        / 'index.html'
    ).read_text(
        encoding='utf-8'
    )


# ---------------------------------------------------------
# History page
# ---------------------------------------------------------

@router.get(
    '/history',
    response_class=HTMLResponse,
    tags=['History'],
)
async def history_page():
    '''Возвращает HTML-страницу истории переводов.'''

    logging.debug(
        'Opening history page'
    )

    return (
        TEMPLATES_DIR
        / 'history.html'
    ).read_text(
        encoding='utf-8'
    )


# ---------------------------------------------------------
# Translate
# ---------------------------------------------------------

@router.post(
    '/translate',
    tags=['FB2'],
)
async def translate(
    file: UploadFile = File(...),
):
    '''
    Загружает FB2, извлекает блоки текста
    и создаёт новую задачу перевода.

    Сам перевод здесь не выполняется.
    После создания задача получает статус queued
    и обрабатывается worker'ами.
    '''

    logging.info(
        'Translation request received: filename=%s',
        file.filename,
    )

    # Проверяем наличие имени файла до начала обработки.
    if not file.filename:

        logging.warning(
            'Translation rejected: filename is empty'
        )

        raise HTTPException(
            status_code=400,
            detail='Файл не выбран.',
        )

    # API принимает только FB2-файлы.
    if not file.filename.lower().endswith(
        '.fb2'
    ):

        logging.warning(
            'Translation rejected: unsupported file type: %s',
            file.filename,
        )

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

    logging.info(
        'Creating translation job: job_id=%s, filename=%s',
        job_id,
        file.filename,
    )

    try:

        # Сначала сохраняем загруженный файл на диск.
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

        logging.debug(
            'Input FB2 saved: job_id=%s, path=%s',
            job_id,
            input_path,
        )

        # Разбираем FB2 и извлекаем переводимые блоки.
        tree = parse_fb2(
            input_path
        )

        blocks = collect_blocks(
            tree
        )

        logging.info(
            'FB2 parsed: job_id=%s, blocks=%d',
            job_id,
            len(blocks),
        )

        if not blocks:

            logging.warning(
                'Translation rejected: no text blocks: job_id=%s',
                job_id,
            )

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

        # Создаём задачу в БД.
        # Статус новой задачи — queued.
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

        logging.info(
            'Translation job created: '
            'job_id=%s, blocks=%d, status=queued',
            job_id,
            len(blocks),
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

        # При любой ошибке после сохранения файла
        # удаляем временный input-файл.
        input_path.unlink(
            missing_ok=True
        )

        logging.exception(
            'FB2 processing error: job_id=%s',
            job_id,
        )

        raise HTTPException(
            status_code=500,
            detail=f'Ошибка FB2: {exc}',
        )


# ---------------------------------------------------------
# Job status
# ---------------------------------------------------------

@router.get(
    '/jobs/{job_id}',
    tags=['Jobs'],
)
async def job_status(
    job_id: str,
):
    '''
    Возвращает текущее состояние задачи
    и рассчитанный процент выполнения.
    '''

    logging.debug(
        'Getting job status: job_id=%s',
        job_id,
    )

    job = get_job(
        job_id
    )

    if job is None:

        logging.warning(
            'Job not found: job_id=%s',
            job_id,
        )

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

    logging.debug(
        'Job status: job_id=%s, status=%s, '
        'completed=%d/%d, progress=%.2f%%',
        job_id,
        job['status'],
        completed,
        total,
        progress,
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

@router.post(
    '/jobs/{job_id}/pause',
    tags=['Jobs'],
)
async def pause_job(
    job_id: str,
):
    '''Ставит задачу на паузу.'''

    logging.info(
        'Pause requested: job_id=%s',
        job_id,
    )

    job = get_job(
        job_id
    )

    if job is None:

        logging.warning(
            'Pause failed: job not found: job_id=%s',
            job_id,
        )

        raise HTTPException(
            status_code=404,
            detail='Задача не найдена.',
        )

    if job['status'] not in (
        'queued',
        'processing',
    ):

        logging.warning(
            'Pause rejected: job_id=%s, status=%s',
            job_id,
            job['status'],
        )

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

    logging.info(
        'Job paused: job_id=%s',
        job_id,
    )

    return {
        'status': 'paused'
    }


# ---------------------------------------------------------
# Resume
# ---------------------------------------------------------

@router.post(
    '/jobs/{job_id}/resume',
    tags=['Jobs'],
)
async def resume_job(
    job_id: str,
):
    '''Возобновляет ранее приостановленную задачу.'''

    logging.info(
        'Resume requested: job_id=%s',
        job_id,
    )

    job = get_job(
        job_id
    )

    if job is None:

        logging.warning(
            'Resume failed: job not found: job_id=%s',
            job_id,
        )

        raise HTTPException(
            status_code=404,
            detail='Задача не найдена.',
        )

    if job['status'] != 'paused':

        logging.warning(
            'Resume rejected: job_id=%s, status=%s',
            job_id,
            job['status'],
        )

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

    logging.info(
        'Job resumed: job_id=%s, status=queued',
        job_id,
    )

    return {
        'status': 'queued'
    }


# ---------------------------------------------------------
# Retry
# ---------------------------------------------------------

@router.post(
    '/jobs/{job_id}/retry',
    tags=['Jobs'],
)
async def retry_job(
    job_id: str,
):
    '''Повторно ставит failed-задачу в очередь.'''

    logging.info(
        'Retry requested: job_id=%s',
        job_id,
    )

    job = get_job(
        job_id
    )

    if job is None:

        logging.warning(
            'Retry failed: job not found: job_id=%s',
            job_id,
        )

        raise HTTPException(
            status_code=404,
            detail='Задача не найдена.',
        )

    if job['status'] != 'failed':

        logging.warning(
            'Retry rejected: job_id=%s, status=%s',
            job_id,
            job['status'],
        )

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

    logging.info(
        'Job queued for retry: job_id=%s',
        job_id,
    )

    return {
        'status': 'queued'
    }


# ---------------------------------------------------------
# Download
# ---------------------------------------------------------

@router.get(
    '/jobs/{job_id}/download',
    tags=['Jobs'],
)
async def download(
    job_id: str,
):
    '''Возвращает готовый переведённый FB2-файл.'''

    logging.info(
        'Download requested: job_id=%s',
        job_id,
    )

    job = get_job(
        job_id
    )

    if job is None:

        logging.warning(
            'Download failed: job not found: job_id=%s',
            job_id,
        )

        raise HTTPException(
            status_code=404,
            detail='Задача не найдена.',
        )

    if job['status'] != 'completed':

        logging.warning(
            'Download rejected: job_id=%s, status=%s',
            job_id,
            job['status'],
        )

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

        logging.error(
            'Output file not found: '
            'job_id=%s, path=%s',
            job_id,
            output_path,
        )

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

    logging.info(
        'Sending translated file: '
        'job_id=%s, path=%s',
        job_id,
        output_path,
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

@router.get(
    '/api/history',
    tags=['History'],
)
async def history():
    '''Возвращает последние задачи из истории переводов.'''

    logging.debug(
        'Getting translation history'
    )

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
                    f'{job['id']}/'
                    f'original'
                ),

                'translated_reader_url': (
                    f'/reader/'
                    f'{job['id']}/'
                    f'translated'
                    if job['status']
                    == 'completed'
                    else None
                ),

                'download_url': (
                    f'/jobs/'
                    f'{job['id']}/'
                    f'download'
                    if job['status']
                    == 'completed'
                    else None
                ),
            }
        )

    logging.debug(
        'Translation history loaded: jobs=%d',
        len(result),
    )

    return result


# ---------------------------------------------------------
# Reader
# ---------------------------------------------------------

@router.get(
    '/reader/{job_id}/{book_type}',
    response_class=HTMLResponse,
    tags=['Reader'],
)
async def reader(
    request: Request,
    job_id: str,
    book_type: str,
):
    '''Отображает оригинальную или переведённую книгу.'''

    logging.info(
        'Reader requested: job_id=%s, type=%s',
        job_id,
        book_type,
    )

    job = get_job(
        job_id
    )

    if job is None:

        logging.warning(
            'Reader failed: job not found: job_id=%s',
            job_id,
        )

        raise HTTPException(
            status_code=404,
            detail='Задача не найдена.',
        )

    if book_type == 'original':

        book_path = Path(
            job['input_path']
        )

        title = (
            f'Оригинал — '
            f'{job['original_filename']}'
        )

    elif book_type == 'translated':

        if job['status'] != 'completed':

            logging.warning(
                'Translated reader rejected: '
                'job_id=%s, status=%s',
                job_id,
                job['status'],
            )

            raise HTTPException(
                status_code=400,
                detail=(
                    'Перевод ещё не завершён.'
                ),
            )

        book_path = Path(
            job['output_path']
        )

        title = (
            f'Перевод — '
            f'{job['original_filename']}'
        )

    else:

        logging.warning(
            'Reader rejected: unknown book type: '
            'job_id=%s, type=%s',
            job_id,
            book_type,
        )

        raise HTTPException(
            status_code=400,
            detail='Неизвестный тип книги.',
        )

    if not book_path.exists():

        logging.error(
            'Reader file not found: '
            'job_id=%s, path=%s',
            job_id,
            book_path,
        )

        raise HTTPException(
            status_code=404,
            detail='Файл книги не найден.',
        )

    try:

        body = build_reader_html(
            path=book_path,
            job_id=job_id,
            title=title,
            book_type=book_type,
        )

        logging.debug(
            'Reader HTML generated: '
            'job_id=%s, type=%s',
            job_id,
            book_type,
        )

        return templates.TemplateResponse(
            request=request,
            name='reader.html',
            context={
                'title': title,
                'body': body,
                'job_id': job_id,
                'book_type': book_type,
            },
        )

    except Exception as exc:

        logging.exception(
            'Reader error: job_id=%s',
            job_id,
        )

        raise HTTPException(
            status_code=500,
            detail=(
                f'Ошибка чтения FB2: {exc}'
            ),
        )


# ---------------------------------------------------------
# Reader image
# ---------------------------------------------------------

@router.get(
    '/reader/{job_id}/{book_type}/image/{image_id}',
    tags=['Reader'],
)
async def reader_image(
    job_id: str,
    book_type: str,
    image_id: str,
):
    '''
    Возвращает изображение из FB2.

    Изображения хранятся внутри FB2 как base64
    в элементах binary.
    '''

    logging.debug(
        'Reader image requested: '
        'job_id=%s, type=%s, image_id=%s',
        job_id,
        book_type,
        image_id,
    )

    job = get_job(
        job_id
    )

    if job is None:

        logging.warning(
            'Reader image failed: job not found: '
            'job_id=%s',
            job_id,
        )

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

            logging.warning(
                'Translated image rejected: '
                'job_id=%s, status=%s',
                job_id,
                job['status'],
            )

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

        logging.warning(
            'Reader image rejected: unknown '
            'book type: job_id=%s, type=%s',
            job_id,
            book_type,
        )

        raise HTTPException(
            status_code=400,
            detail='Неизвестный тип книги.',
        )

    if not book_path.exists():

        logging.error(
            'Reader image file not found: '
            'job_id=%s, path=%s',
            job_id,
            book_path,
        )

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

        # Изображение находится в <binary> и
        # закодировано в base64.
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
                ''.join(
                    element.text or ''
                )
            )

            logging.debug(
                'Reader image loaded: '
                'job_id=%s, image_id=%s, content_type=%s',
                job_id,
                image_id,
                content_type,
            )

            return Response(
                content=raw,
                media_type=content_type,
            )

    except Exception:

        logging.exception(
            'Failed to load FB2 image: '
            'job_id=%s, image_id=%s',
            job_id,
            image_id,
        )

        raise HTTPException(
            status_code=500,
            detail=(
                'Ошибка загрузки изображения.'
            ),
        )

    logging.warning(
        'Reader image not found: '
        'job_id=%s, image_id=%s',
        job_id,
        image_id,
    )

    raise HTTPException(
        status_code=404,
        detail='Изображение не найдено.',
    )


# ---------------------------------------------------------
# Run
# ---------------------------------------------------------

if __name__ == '__main__':
    import re
    import subprocess

    import uvicorn

    result = subprocess.run(
        'ipconfig',
        shell=True,
        capture_output=True,
        text=True
    )

    ip = re.search(r'IPv4[^:]*:\s*([\d.]+)', result.stdout)

    if ip:
        logging.info(f'ip устройства {ip.group(1)}')

    logging.info(
        'Starting application: host=0.0.0.0, port=8003'
    )

    uvicorn.run(
        'app.main:app',
        host='0.0.0.0',
        port=8004,
        log_level='info',
        reload=False,
    )