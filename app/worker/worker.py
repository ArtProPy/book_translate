import asyncio
import logging
from pathlib import Path

from app.db.database import (
    claim_job_finishing,
    claim_next_block,
    get_block_counts,
    get_completed_translations,
    get_job,
    get_job_for_worker,
    mark_job_completed,
    mark_job_failed,
    save_translated_block,
    fail_block,
    restore_completed_job_to_processing,
)

from app.parser.fb2 import (
    build_translated_fb2,
    split_text,
)

from conf.setting import (
    MAX_CONCURRENT_REQUESTS,
    WORKER_COUNT,
)

from app.translator import (
    GoogleTranslator,
)

from app.websocket.manager import manager


logger = logging.getLogger(
    'worker'
)


class TranslationWorker:

    def __init__(self):

        self.stop_event = (
            asyncio.Event()
        )

        self.workers = []

        self.translator = (
            GoogleTranslator(
                source_language='ru',
                target_language='en',
                max_concurrent=(
                    MAX_CONCURRENT_REQUESTS
                ),
                max_retries=5,
            )
        )

    # =====================================================
    # Start
    # =====================================================

    async def start(self):

        logger.info(
            'Starting %d translation workers',
            WORKER_COUNT,
        )

        self.stop_event.clear()

        self.workers.clear()

        for index in range(
            WORKER_COUNT
        ):

            worker_id = index + 1

            task = asyncio.create_task(
                self.worker_loop(
                    worker_id
                )
            )

            self.workers.append(
                task
            )

        await asyncio.sleep(0)

    # =====================================================
    # Stop
    # =====================================================

    async def stop(self):

        logger.info(
            'Stopping translation workers'
        )

        self.stop_event.set()

        if self.workers:

            await asyncio.gather(
                *self.workers,
                return_exceptions=True,
            )

        self.workers.clear()

    # =====================================================
    # Worker loop
    # =====================================================

    async def worker_loop(
        self,
        worker_id: int,
    ):

        logger.info(
            'Worker %s started',
            worker_id,
        )

        while not self.stop_event.is_set():

            try:

                job = await asyncio.to_thread(
                    get_job_for_worker,
                    worker_id,
                    WORKER_COUNT,
                )

                if job is None:

                    await asyncio.sleep(
                        0.5
                    )

                    continue

                job_id = job['id']

                await self.process_job(
                    job_id=job_id,
                    worker_id=worker_id,
                )

            except asyncio.CancelledError:

                break

            except Exception:

                logger.exception(
                    'Worker %s crashed',
                    worker_id,
                )

                await asyncio.sleep(
                    2
                )

        logger.info(
            'Worker %s stopped',
            worker_id,
        )

    # =====================================================
    # Process job
    # =====================================================

    async def process_job(
        self,
        job_id: str,
        worker_id: int,
    ):

        while not self.stop_event.is_set():

            job = await asyncio.to_thread(
                get_job,
                job_id,
            )

            if job is None:
                return

            status = job['status']

            # -------------------------------------------------
            # Если job завершает другой worker —
            # мы освобождаем worker.
            # -------------------------------------------------

            if status in (
                'paused',
                'completed',
                'failed',
                'finishing',
            ):

                return

            # -------------------------------------------------
            # Пытаемся взять block.
            # -------------------------------------------------

            block = await asyncio.to_thread(
                claim_next_block,
                job_id,
            )

            if block is not None:

                await self.process_block(
                    job_id=job_id,
                    block=block,
                    worker_id=worker_id,
                )

                # -------------------------------------------------
                # После каждого блока НЕ держим worker
                # навечно на этой книге.
                #
                # Scheduler на следующем цикле
                # заново распределит workers.
                # -------------------------------------------------

                return

            # -------------------------------------------------
            # Blocks не взяли.
            #
            # Проверяем реальное состояние.
            # -------------------------------------------------

            counts = await asyncio.to_thread(
                get_block_counts,
                job_id,
            )

            logger.debug(
                'Job %s: pending=%s '
                'processing=%s '
                'completed=%s '
                'total=%s',
                job_id,
                counts['pending'],
                counts['processing'],
                counts['completed'],
                counts['total'],
            )

            # -------------------------------------------------
            # Ещё есть workers, которые переводят blocks.
            # -------------------------------------------------

            if counts['processing'] > 0:

                await asyncio.sleep(
                    0.2
                )

                continue

            # -------------------------------------------------
            # КРИТИЧЕСКИЙ FIX
            #
            # Все blocks уже completed.
            #
            # Даже если job.status == queued,
            # пытаемся финализировать.
            # -------------------------------------------------

            if (
                counts['pending'] == 0
                and counts['processing'] == 0
                and counts['completed']
                == counts['total']
                and counts['total'] > 0
            ):

                # Если job всё ещё processing,
                # finish_job сам атомарно заберёт её.

                current_job = await asyncio.to_thread(
                    get_job,
                    job_id,
                )

                if current_job is None:
                    return

                if current_job['status'] == 'queued':

                    # Переводим queued -> processing,
                    # чтобы claim_job_finishing смог
                    # атомарно сделать processing -> finishing.
                    await asyncio.to_thread(
                        restore_completed_job_to_processing,
                        job_id,
                    )

                await self.finish_job(
                    job_id,
                    worker_id,
                )

                return

            # -------------------------------------------------
            # Pending есть, но взять block не удалось.
            # -------------------------------------------------

            if counts['pending'] > 0:

                await asyncio.sleep(
                    0.1
                )

                continue

            logger.warning(
                'Job %s inconsistent state: '
                'pending=%s processing=%s '
                'completed=%s total=%s',
                job_id,
                counts['pending'],
                counts['processing'],
                counts['completed'],
                counts['total'],
            )

            await asyncio.sleep(
                1
            )

    # =====================================================
    # Process block
    # =====================================================

    async def process_block(
        self,
        job_id,
        block,
        worker_id,
    ):

        block_id = block['id']

        block_index = block[
            'block_index'
        ]

        logger.info(
            'Worker %s: Job %s block %s started',
            worker_id,
            job_id,
            block_index,
        )

        try:

            chunks = split_text(
                block['original_text']
            )

            translated_chunks = []

            for chunk_index, chunk in enumerate(
                chunks,
                start=1,
            ):

                if self.stop_event.is_set():

                    raise asyncio.CancelledError

                logger.debug(
                    'Job %s block %s '
                    'chunk %s/%s',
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

            translated_text = ' '.join(
                translated_chunks
            )

            # -------------------------------------------------
            # Самое важное:
            #
            # сначала физически сохраняем completed block.
            # -------------------------------------------------

            saved = await asyncio.to_thread(
                save_translated_block,
                block_id,
                job_id,
                translated_text,
            )

            if saved:

                logger.info(
                    'Worker %s: Job %s block %s completed',
                    worker_id,
                    job_id,
                    block_index,
                )

        except asyncio.CancelledError:

            logger.info(
                'Worker %s cancelled: '
                'Job %s block %s',
                worker_id,
                job_id,
                block_index,
            )

            raise

        except Exception as exc:

            logger.exception(
                'Job %s block %s failed',
                job_id,
                block_index,
            )

            await asyncio.to_thread(
                fail_block,
                block_id,
                str(exc),
            )

            await asyncio.sleep(
                1
            )

    # =====================================================
    # Finish job
    # =====================================================

    async def finish_job(
        self,
        job_id,
        worker_id,
    ):

        current_job = await asyncio.to_thread(
            get_job,
            job_id,
        )

        if current_job is None:
            return

        # -------------------------------------------------
        # Если job queued, но все blocks completed,
        # сначала приводим её к processing.
        # -------------------------------------------------

        if current_job['status'] == 'queued':

            changed = await asyncio.to_thread(
                restore_completed_job_to_processing,
                job_id,
            )

            if not changed:
                return

            current_job = await asyncio.to_thread(
                get_job,
                job_id,
            )

            if current_job is None:
                return

        if current_job['status'] != 'processing':

            return

        counts = await asyncio.to_thread(
            get_block_counts,
            job_id,
        )

        if (
            counts['pending'] != 0
            or counts['processing'] != 0
            or counts['completed']
            != counts['total']
        ):

            return

        # -------------------------------------------------
        # Только один worker может получить True.
        # -------------------------------------------------

        claimed = await asyncio.to_thread(
            claim_job_finishing,
            job_id,
        )

        if not claimed:

            return

        logger.info(
            'Worker %s: Job %s is finishing',
            worker_id,
            job_id,
        )

        try:

            translations = (
                await asyncio.to_thread(
                    get_completed_translations,
                    job_id,
                )
            )

            total_blocks = (
                current_job[
                    'total_blocks'
                ]
            )

            if len(translations) != total_blocks:

                raise RuntimeError(
                    'Количество переводов '
                    'не совпадает с количеством '
                    'блоков: '
                    f'{len(translations)} / '
                    f'{total_blocks}'
                )

            await asyncio.to_thread(
                build_translated_fb2,
                input_path=Path(
                    current_job['input_path']
                ),
                output_path=Path(
                    current_job['output_path']
                ),
                translations=translations,
            )

            completed = await asyncio.to_thread(
                mark_job_completed,
                job_id,
            )

            if completed:

                logger.info(
                    'Job %s completed: %s',
                    job_id,
                    current_job[
                        'output_path'
                    ],
                )

                # notify user via websocket if possible
                try:
                    user_id = current_job.get('user_id')
                    if user_id:
                        payload = {
                            'event': 'history.update',
                            'job_id': job_id,
                            'output_path': current_job.get('output_path'),
                        }
                        await manager.send_personal_message(payload, str(user_id))
                except Exception:
                    logger.exception('Failed to send websocket notification for job %s', job_id)

        except Exception as exc:

            logger.exception(
                'Job %s final FB2 build failed',
                job_id,
            )

            await asyncio.to_thread(
                mark_job_failed,
                job_id,
                str(exc),
            )

            # notify user about failure
            try:
                user_id = current_job.get('user_id')
                if user_id:
                    payload = {
                        'event': 'history.error',
                        'job_id': job_id,
                        'error': str(exc),
                    }
                    await manager.send_personal_message(payload, str(user_id))
            except Exception:
                logger.exception('Failed to send websocket error notification for job %s', job_id)
