import uuid
from datetime import datetime, timezone
from pathlib import Path

import uvicorn
from fastapi import (
    BackgroundTasks,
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
    init_database,
)

from app.jobs import (
    run_translation_job,
)


BASE_DIR = Path(
    __file__
).resolve().parent.parent

UPLOAD_DIR = BASE_DIR / "uploads"
OUTPUT_DIR = BASE_DIR / "output"
TEMPLATES_DIR = BASE_DIR / "templates"


UPLOAD_DIR.mkdir(
    exist_ok=True
)

OUTPUT_DIR.mkdir(
    exist_ok=True
)


init_database()


app = FastAPI(
    title="FB2 Translator",
    version="2.0.0",
)


@app.get(
    "/",
    response_class=HTMLResponse,
)
async def index():

    index_file = (
        TEMPLATES_DIR
        / "index.html"
    )

    return index_file.read_text(
        encoding="utf-8"
    )


@app.post("/translate")
async def translate(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):

    if not file.filename:

        raise HTTPException(
            status_code=400,
            detail="Файл не выбран.",
        )

    if not file.filename.lower().endswith(
        ".fb2"
    ):

        raise HTTPException(
            status_code=400,
            detail="Разрешены только FB2 файлы.",
        )

    job_id = uuid.uuid4().hex

    original_name = Path(
        file.filename
    ).stem

    input_path = (
        UPLOAD_DIR
        / f"{job_id}.fb2"
    )

    output_path = (
        OUTPUT_DIR
        / f"{original_name}_en_{job_id[:8]}.fb2"
    )

    with input_path.open(
        "wb"
    ) as buffer:

        while True:

            chunk = await file.read(
                1024 * 1024
            )

            if not chunk:
                break

            buffer.write(chunk)

    now = datetime.now(
        timezone.utc
    ).isoformat()

    create_job(
        job_id=job_id,
        original_filename=file.filename,
        input_path=str(input_path),
        output_path=str(output_path),
        created_at=now,
    )

    background_tasks.add_task(
        run_translation_job,
        job_id,
        str(input_path),
        str(output_path),
    )

    return {
        "job_id": job_id,
        "status": "queued",
        "message": "Перевод запущен.",
    }


@app.get("/jobs/{job_id}")
async def job_status(
    job_id: str,
):

    job = get_job(
        job_id
    )

    if job is None:

        raise HTTPException(
            status_code=404,
            detail="Задача не найдена.",
        )

    total = (
        job["total_blocks"]
        or 0
    )

    completed = (
        job["completed_blocks"]
        or 0
    )

    if total > 0:

        progress = round(
            completed
            / total
            * 100,
            1,
        )

    else:

        progress = 0

    return {
        "id": job["id"],
        "filename": job[
            "original_filename"
        ],
        "status": job["status"],
        "total_blocks": total,
        "completed_blocks": completed,
        "current_block": job[
            "current_block"
        ],
        "progress": progress,
        "error": job["error"],
        "download_url": (
            f"/jobs/{job_id}/download"
            if job["status"]
            == "completed"
            else None
        ),
    }


@app.get(
    "/jobs/{job_id}/download"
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
            detail="Задача не найдена.",
        )

    if job["status"] != "completed":

        raise HTTPException(
            status_code=400,
            detail="Перевод ещё не завершён.",
        )

    output_path = Path(
        job["output_path"]
    )

    if not output_path.exists():

        raise HTTPException(
            status_code=404,
            detail="Готовый файл не найден.",
        )

    original_name = Path(
        job["original_filename"]
    ).stem

    return FileResponse(
        path=output_path,
        filename=f"{original_name}_en.fb2",
        media_type=(
            "application/x-fictionbook"
        ),
    )

if __name__ == '__main__':
    uvicorn.run(app, host='0.0.0.0', port=8001, log_level='debug')