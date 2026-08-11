import sqlite3
from pathlib import Path
from typing import Optional


BASE_DIR = Path(
    __file__
).resolve().parent.parent


DATABASE_DIR = (
    BASE_DIR / "data"
)

DATABASE_DIR.mkdir(
    exist_ok=True
)


DATABASE_PATH = (
    DATABASE_DIR / "jobs.db"
)


def get_connection():

    connection = sqlite3.connect(
        DATABASE_PATH,
        check_same_thread=False,
    )

    connection.row_factory = (
        sqlite3.Row
    )

    return connection


def init_database():

    connection = get_connection()

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS jobs (

            id TEXT PRIMARY KEY,

            original_filename TEXT NOT NULL,

            input_path TEXT NOT NULL,

            output_path TEXT,

            status TEXT NOT NULL,

            total_blocks INTEGER DEFAULT 0,

            completed_blocks INTEGER DEFAULT 0,

            current_block INTEGER DEFAULT 0,

            error TEXT,

            created_at TEXT NOT NULL,

            updated_at TEXT NOT NULL

        )
        """
    )

    connection.commit()

    connection.close()


def create_job(
    job_id: str,
    original_filename: str,
    input_path: str,
    output_path: str,
    created_at: str,
):

    connection = get_connection()

    connection.execute(
        """
        INSERT INTO jobs (

            id,
            original_filename,
            input_path,
            output_path,
            status,
            created_at,
            updated_at

        )

        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            job_id,
            original_filename,
            input_path,
            output_path,
            "queued",
            created_at,
            created_at,
        ),
    )

    connection.commit()

    connection.close()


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

    fields["updated_at"] = (
        datetime.now(
            timezone.utc
        ).isoformat()
    )

    columns = []

    values = []

    for key, value in fields.items():

        columns.append(
            f"{key} = ?"
        )

        values.append(value)

    values.append(
        job_id
    )

    connection = get_connection()

    connection.execute(
        f"""
        UPDATE jobs
        SET {", ".join(columns)}
        WHERE id = ?
        """,
        values,
    )

    connection.commit()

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