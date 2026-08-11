import asyncio
import logging

import httpx


class TranslationError(Exception):
    pass


class GoogleTranslator:

    URL = (
        'https://translate.googleapis.com/'
        'translate_a/single'
    )

    def __init__(
        self,
        source_language='ru',
        target_language='en',
        max_concurrent=2,
        max_retries=5,
    ):

        self.source_language = (
            source_language
        )

        self.target_language = (
            target_language
        )

        self.max_retries = max_retries

        self.semaphore = asyncio.Semaphore(
            max_concurrent
        )

        self.logger = logging.getLogger(
            'translator'
        )

    async def translate(
        self,
        text: str,
    ):

        if not text.strip():
            return text

        params = [
            ('client', 'gtx'),
            (
                'sl',
                self.source_language,
            ),
            (
                'tl',
                self.target_language,
            ),
            ('dt', 't'),
            ('q', text),
        ]

        async with self.semaphore:

            for attempt in range(
                1,
                self.max_retries + 1,
            ):

                try:

                    self.logger.debug(
                        'Translation request '
                        'attempt=%s chars=%s',
                        attempt,
                        len(text),
                    )

                    async with (
                        httpx.AsyncClient(
                            timeout=60,
                            follow_redirects=True,
                        )
                    ) as client:

                        response = (
                            await client.get(
                                self.URL,
                                params=params,
                            )
                        )

                    if response.status_code in (
                        429,
                        500,
                        502,
                        503,
                        504,
                    ):

                        if (
                            attempt
                            < self.max_retries
                        ):

                            delay = min(
                                60,
                                2 ** (
                                    attempt - 1
                                ),
                            )

                            self.logger.warning(
                                'HTTP %s. '
                                'Retry in %ss',
                                response.status_code,
                                delay,
                            )

                            await asyncio.sleep(
                                delay
                            )

                            continue

                        raise TranslationError(
                            f'HTTP {response.status_code}'
                        )

                    response.raise_for_status()

                    data = response.json()

                    if (
                        not data
                        or not data[0]
                    ):

                        raise TranslationError(
                            'Empty response'
                        )

                    result = []

                    for item in data[0]:

                        if (
                            item
                            and len(item) > 0
                            and item[0]
                        ):

                            result.append(
                                item[0]
                            )

                    translated = "".join(
                        result
                    )

                    if not translated:

                        raise TranslationError(
                            'Empty translation'
                        )

                    return translated

                except (
                    httpx.HTTPError,
                    TranslationError,
                ) as exc:

                    if (
                        attempt
                        >= self.max_retries
                    ):

                        raise TranslationError(
                            str(exc)
                        ) from exc

                    delay = min(
                        60,
                        2 ** (
                            attempt - 1
                        ),
                    )

                    self.logger.warning(
                        'Translation error: %s. '
                        'Retry in %ss',
                        exc,
                        delay,
                    )

                    await asyncio.sleep(
                        delay
                    )

        raise TranslationError(
            'Translation failed'
        )
    