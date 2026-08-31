from contextlib import asynccontextmanager

from fastapi import FastAPI, applications
from fastapi.openapi.docs import get_swagger_ui_html
from starlette.staticfiles import StaticFiles

from app.db.database import init_database, recover_interrupted_jobs
from app.translate.translate import install_language_package
from conf.setting import DESCRIPTION, PROJECT, STATIC_DIR
from app.worker.worker import TranslationWorker
from conf.logger import logging

worker = TranslationWorker()


# ---------------------------------------------------------
# Lifespan
# ---------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):

    init_database()

    install_language_package('ru', 'en')

    recover_interrupted_jobs()

    logging.info(
        'Database initialized'
    )

    await worker.start()

    logging.info(
        'Translation system started'
    )

    yield

    logging.info(
        'Application shutdown'
    )

    await worker.stop()

base_routers = FastAPI(
    title=PROJECT.title().replace('_', ''),
    description=DESCRIPTION,
    version='0.0.1',
    swagger_ui_parameters={'syntaxHighlight': False},
    lifespan=lifespan,
)

base_routers.mount(
    '/static',
    StaticFiles(
        directory=STATIC_DIR
    ),
    name='static',
)
base_routers.mount(
    '/css',
    StaticFiles(directory=STATIC_DIR / 'css'),
    name='css',
)
base_routers.mount(
    '/js',
    StaticFiles(directory=STATIC_DIR / 'js'),
    name='js',
)


def swagger_monkey_patch(*args, **kwargs):
    """Подгрузка скрипта и стилей с другого ресурса для страницы docs."""

    return get_swagger_ui_html(
        *args,
        **kwargs,
        swagger_js_url='https://cdnjs.cloudflare.com/ajax/libs/swagger-ui/5.9.0/'
        'swagger-ui-bundle.js',
        swagger_css_url='https://cdnjs.cloudflare.com/ajax/libs/swagger-ui/5.9.0/'
        'swagger-ui.css',
    )


# Actual monkey patch
applications.get_swagger_ui_html = swagger_monkey_patch
