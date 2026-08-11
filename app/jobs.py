import logging
from pathlib import Path

from app.database import update_job
from app.fb2 import translate_fb2
from app.translator import GoogleTranslator


BASE_DIR = (
    Path(__file__)
    .resolve()
    .parent.parent
)


LOG_DIR = (
    BASE_DIR / "logs"
)

LOG_DIR.mkdir(
    exist_ok=True
)


def get_job_logger(
    job_id: str,
) -> logging.Logger:

    logger_name = (
        f"job.{job_id}"
    )

    logger = logging.getLogger(
        logger_name
    )

    logger.setLevel(
        logging.INFO
    )

    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        "%(asctime)s | "
        "%(levelname)s | "
        "%(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    log_file = (
        LOG_DIR
        / f"{job_id}.log"
    )

    file_handler = (
        logging.FileHandler(
            log_file,
            encoding="utf-8",
        )
    )

    file_handler.setFormatter(
        formatter
    )

    logger.addHandler(
        file_handler
    )

    console_handler = (
        logging.StreamHandler()
    )

    console_handler.setFormatter(
        formatter
    )

    logger.addHandler(
        console_handler
    )

    return logger


async def run_translation_job(
    job_id: str,
    input_path: str,
    output_path: str,
):

    logger = get_job_logger(
        job_id
    )

    logger.info(
        "Starting translation job"
    )

    update_job(
        job_id,
        status="processing",
    )

    try:

        translator = GoogleTranslator(
            source_language="ru",
            target_language="en",
            job_id=job_id,
        )

        await translate_fb2(
            input_path=Path(
                input_path
            ),
            output_path=Path(
                output_path
            ),
            translator=translator,
            job_id=job_id,
            logger=logger,
        )

        update_job(
            job_id,
            status="completed",
        )

        logger.info(
            "Translation completed successfully"
        )

    except Exception as exc:

        logger.exception(
            "Translation failed: %s",
            exc,
        )

        update_job(
            job_id,
            status="failed",
            error=str(exc),
        )

    finally:

        input_file = Path(
            input_path
        )

        if input_file.exists():

            try:

                input_file.unlink()

                logger.info(
                    "Temporary input file removed"
                )

            except Exception:

                logger.exception(
                    "Could not remove "
                    "temporary input file"
                )