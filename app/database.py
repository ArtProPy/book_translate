import sqlite3
from pathlib import Path
from typing import Optional
from datetime import datetime, timezone


BASE_DIR = (
    Path(__file__)
    .resolve()
    .parent.parent
)

DATA_DIR = (
    BASE_DIR / "data"
)

DATA_DIR.mkdir(
    exist_ok=True
)

DATABASE_PATH = (
    DATA_DIR / "jobs.db"
)


# =========================================================
# Helpers
# =========================================================

def utc_now():
    return datetime.now(
        timezone.utc
    ).isoformat()


def get_connection():

    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=30,
        check_same_thread=False,
    )

    connection.row_factory = sqlite3.Row

    connection.execute(
        "PRAGMA journal_mode=WAL"
    )

    connection.execute(
        "PRAGMA foreign_keys=ON"
    )

    connection.execute(
        "PRAGMA busy_timeout=30000"
    )

    return connection


# =========================================================
# Init
# =========================================================

def init_database():

    connection = get_connection()

    try:

        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (

                id TEXT PRIMARY KEY,

                original_filename TEXT NOT NULL,

                input_path TEXT NOT NULL,

                output_path TEXT NOT NULL,

                status TEXT NOT NULL,

                total_blocks INTEGER DEFAULT 0,

                completed_blocks INTEGER DEFAULT 0,

                current_block INTEGER DEFAULT 0,

                error TEXT,

                created_at TEXT NOT NULL,

                updated_at TEXT NOT NULL

            );


            CREATE TABLE IF NOT EXISTS blocks (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                job_id TEXT NOT NULL,

                block_index INTEGER NOT NULL,

                node_index INTEGER NOT NULL,

                node_kind TEXT NOT NULL,

                original_text TEXT NOT NULL,

                original_hash TEXT NOT NULL,

                translated_text TEXT,

                status TEXT NOT NULL
                    DEFAULT 'pending',

                attempts INTEGER DEFAULT 0,

                error TEXT,

                locked_at TEXT,

                completed_at TEXT,

                FOREIGN KEY(job_id)
                    REFERENCES jobs(id)
                    ON DELETE CASCADE,

                UNIQUE(job_id, block_index)

            );


            CREATE INDEX IF NOT EXISTS
            idx_blocks_job_status
            ON blocks(
                job_id,
                status
            );


            CREATE INDEX IF NOT EXISTS
            idx_jobs_status
            ON jobs(
                status
            );


            CREATE INDEX IF NOT EXISTS
            idx_jobs_created_at
            ON jobs(
                created_at
            );


            CREATE INDEX IF NOT EXISTS
            idx_blocks_job_index
            ON blocks(
                job_id,
                block_index
            );
            """
        )

        connection.commit()

    finally:

        connection.close()


# =========================================================
# Create job
# =========================================================

def create_job(
    job_id: str,
    original_filename: str,
    input_path: str,
    output_path: str,
    blocks: list,
    created_at: str,
):

    connection = get_connection()

    try:

        connection.execute(
            """
            INSERT INTO jobs (
                id,
                original_filename,
                input_path,
                output_path,
                status,
                total_blocks,
                completed_blocks,
                current_block,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                original_filename,
                input_path,
                output_path,
                "queued",
                len(blocks),
                0,
                0,
                created_at,
                created_at,
            ),
        )

        connection.executemany(
            """
            INSERT INTO blocks (
                job_id,
                block_index,
                node_index,
                node_kind,
                original_text,
                original_hash,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    job_id,
                    block["block_index"],
                    block["node_index"],
                    block["node_kind"],
                    block["original_text"],
                    block["original_hash"],
                    "pending",
                )
                for block in blocks
            ],
        )

        connection.commit()

    except Exception:

        connection.rollback()

        raise

    finally:

        connection.close()


# =========================================================
# Get job
# =========================================================

def get_job(
    job_id: str,
) -> Optional[dict]:

    connection = get_connection()

    try:

        row = connection.execute(
            """
            SELECT *
            FROM jobs
            WHERE id = ?
            """,
            (job_id,),
        ).fetchone()

        if row is None:
            return None

        return dict(row)

    finally:

        connection.close()


# =========================================================
# Get jobs
# =========================================================

def get_jobs(
    limit: int = 100,
):

    connection = get_connection()

    try:

        rows = connection.execute(
            """
            SELECT *
            FROM jobs
            ORDER BY
                datetime(created_at) DESC,
                id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

        return [
            dict(row)
            for row in rows
        ]

    finally:

        connection.close()


# =========================================================
# Update job
# =========================================================

def update_job(
    job_id: str,
    **fields,
):

    if not fields:
        return

    fields["updated_at"] = utc_now()

    columns = []
    values = []

    allowed_fields = {
        "status",
        "total_blocks",
        "completed_blocks",
        "current_block",
        "error",
        "input_path",
        "output_path",
        "original_filename",
        "created_at",
        "updated_at",
    }

    for key, value in fields.items():

        if key not in allowed_fields:
            raise ValueError(
                f"Unknown jobs field: {key}"
            )

        columns.append(
            f"{key} = ?"
        )

        values.append(value)

    values.append(job_id)

    connection = get_connection()

    try:

        connection.execute(
            f"""
            UPDATE jobs
            SET {", ".join(columns)}
            WHERE id = ?
            """,
            values,
        )

        connection.commit()

    finally:

        connection.close()


# =========================================================
# Recover interrupted jobs
# =========================================================

def recover_interrupted_jobs():

    connection = get_connection()

    try:

        now = utc_now()

        # -------------------------------------------------
        # Возвращаем оборванные blocks.
        # -------------------------------------------------

        connection.execute(
            """
            UPDATE blocks
            SET
                status = 'pending',
                locked_at = NULL
            WHERE status = 'processing'
            """
        )

        # -------------------------------------------------
        # processing jobs -> queued
        # -------------------------------------------------

        connection.execute(
            """
            UPDATE jobs
            SET
                status = 'queued',
                updated_at = ?
            WHERE status = 'processing'
            """,
            (now,),
        )

        # -------------------------------------------------
        # Пересчитываем completed_blocks для всех
        # незавершённых jobs.
        # -------------------------------------------------

        connection.execute(
            """
            UPDATE jobs
            SET
                completed_blocks = (
                    SELECT COUNT(*)
                    FROM blocks
                    WHERE blocks.job_id = jobs.id
                      AND blocks.status = 'completed'
                ),
                updated_at = ?
            WHERE status IN (
                'queued',
                'processing'
            )
            """,
            (now,),
        )

        # -------------------------------------------------
        # КРИТИЧЕСКИЙ FIX
        #
        # Если все blocks уже completed,
        # job обязательно оставляем queued,
        # чтобы scheduler отдал её worker'у
        # для финализации.
        # -------------------------------------------------

        connection.execute(
            """
            UPDATE jobs
            SET
                status = 'queued',
                completed_blocks = total_blocks,
                updated_at = ?
            WHERE status IN (
                'queued',
                'processing'
            )
            AND total_blocks > 0
            AND NOT EXISTS (
                SELECT 1
                FROM blocks
                WHERE blocks.job_id = jobs.id
                  AND blocks.status IN (
                      'pending',
                      'processing'
                  )
            )
            AND (
                SELECT COUNT(*)
                FROM blocks
                WHERE blocks.job_id = jobs.id
                  AND blocks.status = 'completed'
            ) = total_blocks
            """,
            (now,),
        )

        connection.commit()

    finally:

        connection.close()


# =========================================================
# Get active jobs
# =========================================================

def get_active_jobs():

    connection = get_connection()

    try:

        rows = connection.execute(
            """
            SELECT
                jobs.*
            FROM jobs
            WHERE jobs.status IN (
                'queued',
                'processing'
            )
            AND jobs.total_blocks > 0
            ORDER BY
                datetime(jobs.created_at) ASC,
                jobs.id ASC
            """
        ).fetchall()

        return [
            dict(row)
            for row in rows
        ]

    finally:

        connection.close()


# =========================================================
# Scheduler
# =========================================================

def get_job_for_worker(
    worker_id: int,
    worker_count: int,
):

    if worker_count <= 0:
        return None

    if worker_id < 1:
        return None

    connection = get_connection()

    try:

        # -------------------------------------------------
        # Получаем все активные книги.
        #
        # Сюда входят также книги:
        #
        # completed_blocks == total_blocks
        #
        # но status == queued.
        #
        # Это принципиально важно для финализации.
        # -------------------------------------------------

        rows = connection.execute(
            """
            SELECT
                jobs.*,

                (
                    SELECT COUNT(*)
                    FROM blocks
                    WHERE blocks.job_id = jobs.id
                      AND blocks.status = 'pending'
                ) AS pending_count,

                (
                    SELECT COUNT(*)
                    FROM blocks
                    WHERE blocks.job_id = jobs.id
                      AND blocks.status = 'processing'
                ) AS processing_count,

                (
                    SELECT COUNT(*)
                    FROM blocks
                    WHERE blocks.job_id = jobs.id
                      AND blocks.status = 'completed'
                ) AS completed_count

            FROM jobs

            WHERE jobs.status IN (
                'queued',
                'processing'
            )

            AND jobs.total_blocks > 0

            ORDER BY
                datetime(jobs.created_at) ASC,
                jobs.id ASC
            """
        ).fetchall()

        jobs = [
            dict(row)
            for row in rows
        ]

        if not jobs:
            return None

        # -------------------------------------------------
        # Сначала убираем полностью завершённые jobs,
        # если они уже реально completed.
        #
        # Обычно таких здесь нет из-за WHERE.
        # -------------------------------------------------

        active = []

        for job in jobs:

            if (
                job["status"] == "queued"
                and job["completed_count"]
                == job["total_blocks"]
            ):

                active.append(job)

                continue

            if (
                job["pending_count"] > 0
                or job["processing_count"] > 0
            ):

                active.append(job)

        jobs = active

        if not jobs:
            return None

        # -------------------------------------------------
        # Если книга одна:
        #
        # ВСЕ workers -> этой книге.
        #
        # Именно этого ты хотел.
        # -------------------------------------------------

        if len(jobs) == 1:

            return jobs[0]

        # -------------------------------------------------
        # Книг несколько.
        #
        # Распределяем workers максимально равномерно.
        #
        # Например:
        #
        # 10 workers / 2 книги
        # -> 5 / 5
        #
        # 10 workers / 3 книги
        # -> 4 / 3 / 3
        #
        # 10 workers / 4 книги
        # -> 3 / 3 / 2 / 2
        # -------------------------------------------------

        job_count = len(jobs)

        base = (
            worker_count
            // job_count
        )

        remainder = (
            worker_count
            % job_count
        )

        current = 0

        for index, job in enumerate(jobs):

            assigned = (
                base
                + (
                    1
                    if index < remainder
                    else 0
                )
            )

            if assigned <= 0:
                assigned = 1

            if (
                current
                < worker_id
                <= current + assigned
            ):

                return job

            current += assigned

        # -------------------------------------------------
        # Если workers меньше jobs.
        #
        # Например:
        #
        # 3 workers / 5 books
        #
        # Первые 3 книги получают по worker.
        # Остальные будут ждать следующего цикла.
        # -------------------------------------------------

        if worker_id <= job_count:

            return jobs[
                worker_id - 1
            ]

        return jobs[
            (worker_id - 1)
            % job_count
        ]

    finally:

        connection.close()


# =========================================================
# Claim next block
# =========================================================

def claim_next_block(
    job_id: str,
):

    connection = get_connection()

    try:

        connection.execute(
            "BEGIN IMMEDIATE"
        )

        job = connection.execute(
            """
            SELECT *
            FROM jobs
            WHERE id = ?
            """,
            (job_id,),
        ).fetchone()

        if job is None:

            connection.rollback()

            return None

        if job["status"] not in (
            "queued",
            "processing",
        ):

            connection.rollback()

            return None

        # -------------------------------------------------
        # Если книга уже полностью переведена,
        # block брать нельзя.
        # Worker после этого перейдёт к finish_job.
        # -------------------------------------------------

        completed_count = connection.execute(
            """
            SELECT COUNT(*) AS count
            FROM blocks
            WHERE job_id = ?
              AND status = 'completed'
            """,
            (job_id,),
        ).fetchone()["count"]

        if (
            job["total_blocks"] > 0
            and completed_count
            >= job["total_blocks"]
        ):

            connection.rollback()

            return None

        row = connection.execute(
            """
            SELECT *
            FROM blocks
            WHERE job_id = ?
              AND status = 'pending'
            ORDER BY
                block_index ASC
            LIMIT 1
            """,
            (job_id,),
        ).fetchone()

        if row is None:

            connection.rollback()

            return None

        now = utc_now()

        updated = connection.execute(
            """
            UPDATE blocks
            SET
                status = 'processing',
                attempts = attempts + 1,
                locked_at = ?,
                error = NULL
            WHERE id = ?
              AND status = 'pending'
            """,
            (
                now,
                row["id"],
            ),
        )

        if updated.rowcount != 1:

            connection.rollback()

            return None

        connection.execute(
            """
            UPDATE jobs
            SET
                status = 'processing',
                current_block = ?,
                updated_at = ?
            WHERE id = ?
              AND status IN (
                  'queued',
                  'processing'
              )
            """,
            (
                row["block_index"],
                now,
                job_id,
            ),
        )

        connection.commit()

        return dict(row)

    except Exception:

        connection.rollback()

        raise

    finally:

        connection.close()


# =========================================================
# Save translated block
# =========================================================

def save_translated_block(
    block_id: int,
    job_id: str,
    translated_text: str,
):

    now = utc_now()

    connection = get_connection()

    try:

        connection.execute(
            "BEGIN IMMEDIATE"
        )

        row = connection.execute(
            """
            SELECT status
            FROM blocks
            WHERE id = ?
              AND job_id = ?
            """,
            (
                block_id,
                job_id,
            ),
        ).fetchone()

        if row is None:

            connection.rollback()

            raise RuntimeError(
                "Block not found."
            )

        # -------------------------------------------------
        # Повторное сохранение completed block
        # не должно ломать счётчик.
        # -------------------------------------------------

        if row["status"] == "completed":

            connection.commit()

            return False

        if row["status"] != "processing":

            connection.rollback()

            raise RuntimeError(
                f"Invalid block state: "
                f"{row['status']}"
            )

        connection.execute(
            """
            UPDATE blocks
            SET
                translated_text = ?,
                status = 'completed',
                completed_at = ?,
                locked_at = NULL,
                error = NULL
            WHERE id = ?
              AND job_id = ?
              AND status = 'processing'
            """,
            (
                translated_text,
                now,
                block_id,
                job_id,
            ),
        )

        connection.execute(
            """
            UPDATE jobs
            SET
                completed_blocks = (
                    SELECT COUNT(*)
                    FROM blocks
                    WHERE blocks.job_id = jobs.id
                      AND blocks.status = 'completed'
                ),
                updated_at = ?
            WHERE id = ?
            """,
            (
                now,
                job_id,
            ),
        )

        connection.commit()

        return True

    except Exception:

        connection.rollback()

        raise

    finally:

        connection.close()


# =========================================================
# Fail block
# =========================================================

def fail_block(
    block_id: int,
    error: str,
):

    connection = get_connection()

    try:

        connection.execute(
            """
            UPDATE blocks
            SET
                status = 'pending',
                locked_at = NULL,
                error = ?
            WHERE id = ?
              AND status = 'processing'
            """,
            (
                error,
                block_id,
            ),
        )

        connection.commit()

    finally:

        connection.close()


# =========================================================
# Block counts
# =========================================================

def get_block_counts(
    job_id: str,
):

    connection = get_connection()

    try:

        rows = connection.execute(
            """
            SELECT
                status,
                COUNT(*) AS count
            FROM blocks
            WHERE job_id = ?
            GROUP BY status
            """,
            (job_id,),
        ).fetchall()

        counts = {
            "pending": 0,
            "processing": 0,
            "completed": 0,
            "total": 0,
        }

        for row in rows:

            status = row["status"]
            count = row["count"]

            if status in counts:
                counts[status] = count

        counts["total"] = sum(
            counts[status]
            for status in (
                "pending",
                "processing",
                "completed",
            )
        )

        return counts

    finally:

        connection.close()


def count_pending_blocks(
    job_id: str,
):

    connection = get_connection()

    try:

        row = connection.execute(
            """
            SELECT COUNT(*) AS count
            FROM blocks
            WHERE job_id = ?
              AND status != 'completed'
            """,
            (job_id,),
        ).fetchone()

        return row["count"]

    finally:

        connection.close()


def count_blocks_by_status(
    job_id: str,
    status: str,
):

    connection = get_connection()

    try:

        row = connection.execute(
            """
            SELECT COUNT(*) AS count
            FROM blocks
            WHERE job_id = ?
              AND status = ?
            """,
            (
                job_id,
                status,
            ),
        ).fetchone()

        return row["count"]

    finally:

        connection.close()


# =========================================================
# Completed translations
# =========================================================

def get_completed_translations(
    job_id: str,
):

    connection = get_connection()

    try:

        rows = connection.execute(
            """
            SELECT
                block_index,
                node_index,
                node_kind,
                original_text,
                original_hash,
                translated_text
            FROM blocks
            WHERE job_id = ?
              AND status = 'completed'
            ORDER BY
                block_index ASC
            """,
            (job_id,),
        ).fetchall()

        return [
            dict(row)
            for row in rows
        ]

    finally:

        connection.close()


# =========================================================
# Claim job finishing
# =========================================================

def claim_job_finishing(
    job_id: str,
):

    connection = get_connection()

    try:

        connection.execute(
            "BEGIN IMMEDIATE"
        )

        job = connection.execute(
            """
            SELECT
                status,
                total_blocks
            FROM jobs
            WHERE id = ?
            """,
            (job_id,),
        ).fetchone()

        if job is None:

            connection.rollback()

            return False

        if job["status"] != "processing":

            connection.rollback()

            return False

        counts = connection.execute(
            """
            SELECT
                COUNT(*) AS total,

                SUM(
                    CASE
                        WHEN status = 'pending'
                        THEN 1
                        ELSE 0
                    END
                ) AS pending,

                SUM(
                    CASE
                        WHEN status = 'processing'
                        THEN 1
                        ELSE 0
                    END
                ) AS processing,

                SUM(
                    CASE
                        WHEN status = 'completed'
                        THEN 1
                        ELSE 0
                    END
                ) AS completed

            FROM blocks

            WHERE job_id = ?
            """,
            (job_id,),
        ).fetchone()

        total = counts["total"] or 0
        pending = counts["pending"] or 0
        processing = counts["processing"] or 0
        completed = counts["completed"] or 0

        if (
            total == 0
            or pending != 0
            or processing != 0
            or completed != total
            or total != job["total_blocks"]
        ):

            connection.rollback()

            return False

        now = utc_now()

        updated = connection.execute(
            """
            UPDATE jobs
            SET
                status = 'finishing',
                completed_blocks = ?,
                updated_at = ?
            WHERE id = ?
              AND status = 'processing'
            """,
            (
                completed,
                now,
                job_id,
            ),
        )

        if updated.rowcount != 1:

            connection.rollback()

            return False

        connection.commit()

        return True

    except Exception:

        connection.rollback()

        raise

    finally:

        connection.close()


# =========================================================
# Mark completed
# =========================================================

def mark_job_completed(
    job_id: str,
):

    connection = get_connection()

    try:

        now = utc_now()

        updated = connection.execute(
            """
            UPDATE jobs
            SET
                status = 'completed',
                completed_blocks = total_blocks,
                current_block = total_blocks,
                error = NULL,
                updated_at = ?
            WHERE id = ?
              AND status = 'finishing'
            """,
            (
                now,
                job_id,
            ),
        )

        connection.commit()

        return (
            updated.rowcount == 1
        )

    finally:

        connection.close()


# =========================================================
# Mark failed
# =========================================================

def mark_job_failed(
    job_id: str,
    error: str,
):

    connection = get_connection()

    try:

        now = utc_now()

        connection.execute(
            """
            UPDATE jobs
            SET
                status = 'failed',
                error = ?,
                updated_at = ?
            WHERE id = ?
              AND status IN (
                  'processing',
                  'finishing'
              )
            """,
            (
                error,
                now,
                job_id,
            ),
        )

        connection.commit()

    finally:

        connection.close()


# =========================================================
# Legacy helper
# =========================================================

def get_next_pending_job():

    connection = get_connection()

    try:

        row = connection.execute(
            """
            SELECT
                jobs.*
            FROM jobs
            WHERE jobs.status IN (
                'queued',
                'processing'
            )
            AND jobs.total_blocks > 0

            AND (

                EXISTS (
                    SELECT 1
                    FROM blocks
                    WHERE blocks.job_id = jobs.id
                      AND blocks.status = 'pending'
                )

                OR

                (
                    NOT EXISTS (
                        SELECT 1
                        FROM blocks
                        WHERE blocks.job_id = jobs.id
                          AND blocks.status IN (
                              'pending',
                              'processing'
                          )
                    )

                    AND (
                        SELECT COUNT(*)
                        FROM blocks
                        WHERE blocks.job_id = jobs.id
                          AND blocks.status = 'completed'
                    ) = jobs.total_blocks
                )
            )

            ORDER BY
                datetime(jobs.created_at) ASC,
                jobs.id ASC

            LIMIT 1
            """
        ).fetchone()

        if row is None:
            return None

        return dict(row)

    finally:

        connection.close()


# =========================================================
# Delete
# =========================================================

def delete_job(
    job_id: str,
):

    connection = get_connection()

    try:

        connection.execute(
            """
            DELETE FROM jobs
            WHERE id = ?
            """,
            (job_id,),
        )

        connection.commit()

    finally:

        connection.close()


def restore_completed_job_to_processing(
    job_id: str,
):
    connection = get_connection()

    try:

        now = utc_now()

        updated = connection.execute(
            """
            UPDATE jobs
            SET
                status = 'processing',
                completed_blocks = total_blocks,
                updated_at = ?
            WHERE id = ?
              AND status = 'queued'
              AND total_blocks > 0
              AND completed_blocks = total_blocks
              AND NOT EXISTS (
                  SELECT 1
                  FROM blocks
                  WHERE blocks.job_id = jobs.id
                    AND blocks.status IN (
                        'pending',
                        'processing'
                    )
              )
            """,
            (
                now,
                job_id,
            ),
        )

        connection.commit()

        return updated.rowcount == 1

    finally:

        connection.close()