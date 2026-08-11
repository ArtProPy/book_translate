import sqlite3
from pathlib import Path
from typing import Optional


BASE_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = BASE_DIR / 'data'
DATA_DIR.mkdir(exist_ok=True)

DATABASE_PATH = DATA_DIR / 'jobs.db'


def get_connection():
    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=30,
        check_same_thread=False,
    )

    connection.row_factory = sqlite3.Row

    connection.execute(
        'PRAGMA journal_mode=WAL'
    )

    connection.execute(
        'PRAGMA foreign_keys=ON'
    )

    return connection


def init_database():
    connection = get_connection()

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

            status TEXT NOT NULL DEFAULT 'pending',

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
        ON blocks(job_id, status);


        CREATE INDEX IF NOT EXISTS
        idx_jobs_status
        ON jobs(status);
        """
    )

    connection.commit()
    connection.close()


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
                'queued',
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
                    block['block_index'],
                    block['node_index'],
                    block['node_kind'],
                    block['original_text'],
                    block['original_hash'],
                    'pending',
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


def get_job(
    job_id: str,
) -> Optional[dict]:

    connection = get_connection()

    row = connection.execute(
        """
        SELECT *
        FROM jobs
        WHERE id = ?
        """,
        (job_id,),
    ).fetchone()

    connection.close()

    if row is None:
        return None

    return dict(row)


def get_jobs(
    limit: int = 100,
):

    connection = get_connection()

    rows = connection.execute(
        """
        SELECT *
        FROM jobs
        ORDER BY created_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()

    connection.close()

    return [
        dict(row)
        for row in rows
    ]


def update_job(
    job_id: str,
    **fields,
):

    if not fields:
        return

    from datetime import (
        datetime,
        timezone,
    )

    fields['updated_at'] = (
        datetime.now(
            timezone.utc
        ).isoformat()
    )

    columns = []
    values = []

    for key, value in fields.items():

        columns.append(
            f'{key} = ?'
        )

        values.append(value)

    values.append(job_id)

    connection = get_connection()

    connection.execute(
        f"""
        UPDATE jobs
        SET {', '.join(columns)}
        WHERE id = ?
        """,
        values,
    )

    connection.commit()
    connection.close()


def recover_interrupted_jobs():

    connection = get_connection()

    connection.execute(
        """
        UPDATE blocks
        SET
            status = 'pending',
            locked_at = NULL
        WHERE status = 'processing'
        """
    )

    connection.execute(
        """
        UPDATE jobs
        SET status = 'queued'
        WHERE status = 'processing'
        """
    )

    connection.commit()
    connection.close()


def claim_next_block(job_id: str):
    from datetime import datetime, timezone

    connection = get_connection()

    try:
        connection.execute('BEGIN IMMEDIATE')

        job = connection.execute(
            """
            SELECT status
            FROM jobs
            WHERE id = ?
            """,
            (job_id,),
        ).fetchone()

        if job is None:
            connection.rollback()
            return None

        if job['status'] not in (
            'queued',
            'processing',
        ):
            connection.rollback()
            return None

        row = connection.execute(
            """
            SELECT *
            FROM blocks
            WHERE job_id = ?
              AND status = 'pending'
            ORDER BY block_index
            LIMIT 1
            """,
            (job_id,),
        ).fetchone()

        if row is None:
            connection.rollback()

            # Важно:
            # здесь НЕ надо считать задачу завершённой.
            # Возможно, другой worker сейчас обрабатывает
            # последний блок.

            return None

        now = datetime.now(
            timezone.utc
        ).isoformat()

        connection.execute(
            """
            UPDATE blocks
            SET
                status = 'processing',
                attempts = attempts + 1,
                locked_at = ?,
                error = NULL
            WHERE id = ?
            """,
            (
                now,
                row['id'],
            ),
        )

        connection.execute(
            """
            UPDATE jobs
            SET
                status = 'processing',
                current_block = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                row['block_index'],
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


def save_translated_block(
    block_id: int,
    job_id: str,
    translated_text: str,
):

    from datetime import (
        datetime,
        timezone,
    )

    now = datetime.now(
        timezone.utc
    ).isoformat()

    connection = get_connection()

    try:

        connection.execute(
            """
            UPDATE blocks
            SET
                translated_text = ?,
                status = 'completed',
                completed_at = ?,
                locked_at = NULL
            WHERE id = ?
              AND job_id = ?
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
                    WHERE job_id = ?
                      AND status = 'completed'
                ),
                updated_at = ?
            WHERE id = ?
            """,
            (
                job_id,
                now,
                job_id,
            ),
        )

        connection.commit()

    except Exception:

        connection.rollback()

        raise

    finally:

        connection.close()


def fail_block(
    block_id: int,
    error: str,
):

    connection = get_connection()

    connection.execute(
        """
        UPDATE blocks
        SET
            status = 'pending',
            locked_at = NULL,
            error = ?
        WHERE id = ?
        """,
        (
            error,
            block_id,
        ),
    )

    connection.commit()
    connection.close()


def get_next_pending_job():

    connection = get_connection()

    row = connection.execute(
        """
        SELECT *
        FROM jobs
        WHERE status = 'queued'
        ORDER BY created_at
        LIMIT 1
        """
    ).fetchone()

    connection.close()

    if row is None:
        return None

    return dict(row)


def count_pending_blocks(
    job_id: str,
):

    connection = get_connection()

    row = connection.execute(
        """
        SELECT COUNT(*) AS count
        FROM blocks
        WHERE job_id = ?
          AND status != 'completed'
        """,
        (job_id,),
    ).fetchone()

    connection.close()

    return row['count']


def get_completed_translations(
    job_id: str,
):

    connection = get_connection()

    rows = connection.execute(
        """
        SELECT
            node_index,
            node_kind,
            original_text,
            original_hash,
            translated_text
        FROM blocks
        WHERE job_id = ?
          AND status = 'completed'
        ORDER BY block_index
        """,
        (job_id,),
    ).fetchall()

    connection.close()

    return [
        dict(row)
        for row in rows
    ]


def delete_job(
    job_id: str,
):

    connection = get_connection()

    connection.execute(
        """
        DELETE FROM jobs
        WHERE id = ?
        """,
        (job_id,),
    )

    connection.commit()
    connection.close()