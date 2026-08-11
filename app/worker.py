import asyncio
import logging
from pathlib import Path

from app.database import (
    claim_next_block,
    count_pending_blocks,
    fail_block,
    get_job,
    get_next_pending_job,
    get_completed_translations,
    save_translated_block,
    update_job,
)

from app.fb2 import (
    build_translated_fb2,
    split_text,
)

from app.translator import (
    GoogleTranslator,
    TranslationError,
)


logger = logging.getLogger(
    "worker"
)


WORKER_COUNT = 3
MAX_CONCURRENT_REQUESTS = 2


class TranslationWorker:

    def __init__(self):

        self.stop_event = (
            asyncio.Event()
        )

        self.workers = []

        self.translator = (
            GoogleTranslator(
                source_language="ru",
                target_language="en",
                max_concurrent=(
                    MAX_CONCURRENT_REQUESTS
                ),
                max_retries=5,
            )
        )

    async def start(self):

        logger.info(
            "Starting %d translation workers",
            WORKER_COUNT,
        )

        for index in range(
            WORKER_COUNT
        ):

            task = asyncio.create_task(
                self.worker_loop(
                    index + 1
                )
            )

            self.workers.append(task)

    async def stop(self):

        logger.info(
            "Stopping translation workers"
        )

        self.stop_event.set()

        if self.workers:

            await asyncio.gather(
                *self.workers,
                return_exceptions=True,
            )

    async def worker_loop(
        self,
        worker_id: int,
    ):

        logger.info(
            "Worker %s started",
            worker_id,
        )

        while not self.stop_event.is_set():

            try:

                job = (
                    get_next_pending_job()
                )

                if job is None:

                    await asyncio.sleep(
                        1
                    )

                    continue

                await self.process_job(
                    job,
                    worker_id,
                )

            except asyncio.CancelledError:

                break

            except Exception:

                logger.exception(
                    "Worker %s crashed "
                    "inside loop",
                    worker_id,
                )

                await asyncio.sleep(
                    2
                )

        logger.info(
            "Worker %s stopped",
            worker_id,
        )

    async def process_job(
        self,
        job,
        worker_id,
    ):

        job_id = job["id"]

        logger.info(
            "Worker %s processing job %s",
            worker_id,
            job_id,
        )

        while not self.stop_event.is_set():

            current_job = get_job(
                job_id
            )

            if current_job is None:
                return

            if current_job["status"] == "paused":

                logger.info(
                    "Job %s paused",
                    job_id,
                )

                return

            if current_job["status"] in (
                "completed",
                "failed",
            ):

                return

            block = claim_next_block(
                job_id
            )

            if block is None:

                pending = (
                    count_pending_blocks(
                        job_id
                    )
                )

                if pending == 0:

                    await self.finish_job(
                        current_job
                    )

                return

            await self.process_block(
                job_id,
                block,
            )

    async def process_block(
        self,
        job_id,
        block,
    ):

        block_id = block["id"]

        block_index = (
            block["block_index"]
        )

        logger.info(
            "Job %s: block %s started",
            job_id,
            block_index,
        )

        try:

            chunks = split_text(
                block["original_text"]
            )

            translated_chunks = []

            for chunk_index, chunk in enumerate(
                chunks,
                start=1,
            ):

                logger.debug(
                    "Job %s block %s "
                    "chunk %s/%s",
                    job_id,
                    block_index,
                    chunk_index,
                    len(chunks),
                )

                translated = (
                    await self.translator.translate(
                        chunk
                    )
                )

                translated_chunks.append(
                    translated
                )

            translated_text = " ".join(
                translated_chunks
            )

            # КЛЮЧЕВОЙ МОМЕНТ:
            #
            # После этого вызова перевод
            # физически записан в SQLite.
            #
            # Если компьютер выключится
            # через секунду — этот блок
            # уже не потребуется переводить.

            save_translated_block(
                block_id=block_id,
                job_id=job_id,
                translated_text=translated_text,
            )

            job = get_job(
                job_id
            )

            if job:

                progress = 0

                if job["total_blocks"]:

                    progress = round(
                        job[
                            "completed_blocks"
                        ]
                        / job[
                            "total_blocks"
                        ]
                        * 100,
                        2,
                    )

                logger.info(
                    "Job %s: block %s completed "
                    "(%s%%)",
                    job_id,
                    block_index,
                    progress,
                )

        except Exception as exc:

            logger.exception(
                "Job %s: block %s failed",
                job_id,
                block_index,
            )

            fail_block(
                block_id,
                str(exc),
            )

            await asyncio.sleep(
                1
            )

    async def finish_job(
        self,
        job,
    ):

        job_id = job["id"]

        logger.info(
            "Job %s: building final FB2",
            job_id,
        )

        translations = (
            get_completed_translations(
                job_id
            )
        )

        if len(translations) != (
            job["total_blocks"]
        ):

            logger.warning(
                "Job %s: expected %s "
                "translations, got %s",
                job_id,
                job["total_blocks"],
                len(translations),
            )

            return

        try:

            build_translated_fb2(
                input_path=Path(
                    job["input_path"]
                ),
                output_path=Path(
                    job["output_path"]
                ),
                translations=translations,
            )

            update_job(
                job_id,
                status="completed",
                completed_blocks=(
                    job["total_blocks"]
                ),
            )

            logger.info(
                "Job %s completed: %s",
                job_id,
                job["output_path"],
            )

        except Exception as exc:

            logger.exception(
                "Job %s: final FB2 build failed",
                job_id,
            )

            update_job(
                job_id,
                status="failed",
                error=str(exc),
            )