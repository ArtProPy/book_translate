INIT_DB = """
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

INSERT_JOB = """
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
"""

INSERT_BLOCKS = """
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
"""

GET_JOBS = """
    SELECT *
    FROM jobs
    ORDER BY
        datetime(created_at) DESC,
        id DESC
    LIMIT ?
"""

UPDATE_BLOCKS = """
    UPDATE blocks
    SET
        status = 'pending',
        locked_at = NULL
    WHERE status = 'processing'
"""

UPDATE_JOBS = """
    UPDATE jobs
    SET
        status = 'queued',
        updated_at = ?
    WHERE status = 'processing'
"""

UPDATE_BLOCKS_2 = """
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
"""

UPDATE_JOBS_2 = """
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
"""

SELECT_JOBS = """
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

SELECT_JOBS_2 = """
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

SELECT = """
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
"""

RESTORE_COMPLETED_JOB_UPDATE = """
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
"""
