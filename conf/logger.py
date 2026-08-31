import logging
from logging.handlers import TimedRotatingFileHandler

from conf.setting import LOG_DIR, PROJECT

handler = TimedRotatingFileHandler(
    f'{LOG_DIR}/log_{PROJECT}.log',
    when='midnight',
    interval=1,
    backupCount=7,
    encoding='utf-8',
)

logging.basicConfig(
    level=logging.DEBUG,
    format=(
        '%(asctime)s | '
        '%(levelname)s | '
        '%(name)s | '
        '%(message)s'
    ),
    handlers=[
        handler,
        logging.StreamHandler(),
    ],
)

# убираем логи `argostranslate`
logging.getLogger('argostranslate').setLevel(logging.WARNING)
