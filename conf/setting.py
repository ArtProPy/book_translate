import os
from pathlib import Path

# Название проекта
PROJECT = os.getenv('PROJECT', 'BookTranslate')
DESCRIPTION = os.getenv('DESCRIPTION', 'Оно живое.')

PROJECT_DIR = os.getenv(
    'BASE_DIR', (
        Path(__file__).resolve().parent.parent
    )
)
BASE_DIR = PROJECT_DIR.parent / f'{PROJECT}_files'

# ===================== DB =========================================================
DATA_DIR = BASE_DIR / 'data'
DATABASE_PATH = DATA_DIR / 'jobs.db'

# ===================== Files ======================================================
UPLOAD_DIR = BASE_DIR / 'uploads'
OUTPUT_DIR = BASE_DIR / 'output'

# ===================== Logs =======================================================
LOG_DIR = BASE_DIR / 'logs'

# ===================== Front ======================================================
TEMPLATES_DIR = PROJECT_DIR / 'app' / 'templates'
STATIC_DIR = PROJECT_DIR / 'app' / 'static'


for directory in (
    DATA_DIR,
    UPLOAD_DIR,
    OUTPUT_DIR,
    LOG_DIR,
):
    directory.mkdir(
        parents=True,
        exist_ok=True
    )

WORKER_COUNT = os.getenv('WORKER_COUNT', 5)
MAX_CONCURRENT_REQUESTS = os.getenv('MAX_CONCURRENT_REQUESTS', 3)
