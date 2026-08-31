import asyncio
import logging
import os
import random
from abc import ABC, abstractmethod
from email.utils import parsedate_to_datetime
from time import time
from typing import Optional

import httpx


logger = logging.getLogger('translator')


# ============================================================
# Exceptions
# ============================================================

# todo Проверить необходимость данного кода (всего файла)
class TranslationError(Exception):
    """Base exception for translation failures."""


# ============================================================
# Base backend
# ============================================================


class TranslationBackend(ABC):
    name: str

    @abstractmethod
    async def translate(self, text: str) -> str:
        raise NotImplementedError

    async def close(self) -> None:
        pass


# ============================================================
# Router
# ============================================================


class TranslationRouter:
    """
    Tries translation backends in order.

    Example:

        router = TranslationRouter([
            GoogleTranslator(),
            DeepLTranslator(),
        ])

        result = await router.translate('Привет!')
    """

    def __init__(self, translators):
        if not translators:
            raise ValueError(
                'At least one translator is required'
            )

        self.translators = list(translators)

        self.logger = logging.getLogger(
            'translator.router'
        )

    async def translate(self, text: str) -> str:
        errors = []

        for translator in self.translators:
            try:
                self.logger.debug(
                    'Trying translator=%s chars=%s',
                    translator.name,
                    len(text),
                )

                result = await translator.translate(
                    text
                )

                self.logger.debug(
                    'Translation succeeded '
                    'translator=%s chars=%s',
                    translator.name,
                    len(text),
                )

                return result

            except Exception as exc:
                self.logger.warning(
                    'Translator %s failed: %s',
                    translator.name,
                    exc,
                )

                errors.append(
                    f'{translator.name}: {exc}'
                )

        raise TranslationError(
            'All translators failed: '
            + '; '.join(errors)
        )

    async def close(self) -> None:
        for translator in self.translators:
            try:
                await translator.close()

            except Exception:
                self.logger.exception(
                    'Failed to close translator %s',
                    translator.name,
                )


# ============================================================
# Shared HTTP translator base
# ============================================================


class HTTPTranslationBackend(
    TranslationBackend
):
    """
    Common functionality for HTTP translation backends.

    Provides:
        - shared AsyncClient
        - concurrency limit
        - request rate limit
        - global cooldown
        - Retry-After parsing
        - exponential backoff
    """

    def __init__(
        self,
        *,
        max_concurrent: int = 2,
        requests_per_second: float = 1.0,
        max_retries: int = 3,
        timeout: float = 60.0,
        user_agent: str = 'translation-client/1.0',
    ):
        if max_concurrent < 1:
            raise ValueError(
                'max_concurrent must be >= 1'
            )

        if requests_per_second <= 0:
            raise ValueError(
                'requests_per_second must be > 0'
            )

        if max_retries < 1:
            raise ValueError(
                'max_retries must be >= 1'
            )

        self.max_retries = max_retries

        # Maximum simultaneous HTTP requests.
        self.semaphore = asyncio.Semaphore(
            max_concurrent
        )

        # Minimum interval between requests.
        self.min_request_interval = (
            1.0 / requests_per_second
        )

        self._rate_lock = asyncio.Lock()
        self._next_request_at = 0.0

        # Global cooldown after 429.
        self._cooldown_lock = asyncio.Lock()
        self._cooldown_until = 0.0

        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(
                timeout,
                connect=10.0,
            ),
            follow_redirects=True,
            limits=httpx.Limits(
                max_connections=max_concurrent,
                max_keepalive_connections=max_concurrent,
            ),
            headers={
                'Accept': (
                    'application/json, text/plain, */*'
                ),
                'Accept-Language': (
                    'ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7'
                ),
                'User-Agent': (
                    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                    'AppleWebKit/537.36 (KHTML, like Gecko) '
                    'Chrome/139.0.0.0 Safari/537.36'
                ),
                'Referer': (
                    'https://translate.google.com/'
                ),
            },
        )

    async def close(self) -> None:
        await self.client.aclose()

    async def _before_request(self) -> None:
        """
        Apply global cooldown and rate limiting.
        """

        await self._wait_for_cooldown()
        await self._wait_for_rate_limit()

    async def _wait_for_rate_limit(self) -> None:
        """
        Global serialized request scheduler.

        Guarantees that requests from this backend are started
        no more frequently than min_request_interval.
        """

        async with self._rate_lock:
            loop = asyncio.get_running_loop()

            now = loop.time()

            if self._next_request_at > now:
                await asyncio.sleep(
                    self._next_request_at - now
                )

            jitter = random.uniform(
                0.0,
                min(
                    1.0,
                    self.min_request_interval * 0.25,
                ),
            )

            self._next_request_at = (
                loop.time()
                + self.min_request_interval
                + jitter
            )

    async def _wait_for_cooldown(self) -> None:
        """
        Wait if this backend recently received 429.
        """

        async with self._cooldown_lock:
            loop = asyncio.get_running_loop()

            wait = (
                self._cooldown_until
                - loop.time()
            )

        if wait > 0:
            logger.debug(
                '%s cooldown active. '
                'Waiting %.1fs',
                self.name,
                wait,
            )

            await asyncio.sleep(wait)

    async def _set_cooldown(
        self,
        delay: float,
    ) -> None:
        """
        Extends the global backend cooldown.
        """

        loop = asyncio.get_running_loop()

        new_until = (
            loop.time() + delay
        )

        async with self._cooldown_lock:
            self._cooldown_until = max(
                self._cooldown_until,
                new_until,
            )

    @staticmethod
    def _parse_retry_after(
        response: Optional[httpx.Response],
    ) -> Optional[float]:
        if response is None:
            return None

        value = response.headers.get(
            'Retry-After'
        )

        if not value:
            return None

        # Retry-After: 30
        try:
            return max(
                0.0,
                float(value),
            )
        except ValueError:
            pass

        # Retry-After: HTTP date
        try:
            retry_date = parsedate_to_datetime(
                value
            )

            delay = (
                retry_date.timestamp()
                - time()
            )

            return max(
                0.0,
                delay,
            )

        except (
            TypeError,
            ValueError,
            OverflowError,
        ):
            return None

    @classmethod
    def _get_retry_delay(
        cls,
        response: Optional[httpx.Response],
        attempt: int,
        *,
        rate_limit: bool,
    ) -> float:

        retry_after = cls._parse_retry_after(
            response
        )

        if retry_after is not None:
            return min(
                120.0,
                retry_after,
            )

        if rate_limit:
            base = min(
                120.0,
                10.0 * (2 ** (attempt - 1)),
            )
        else:
            base = min(
                60.0,
                2.0 ** (attempt - 1),
            )

        return base + random.uniform(
            0.0,
            min(2.0, base * 0.25),
        )


# ============================================================
# Google GTX
# ============================================================


class GoogleTranslator(
    HTTPTranslationBackend
):
    """
    Google Translate GTX backend.

    This uses the unofficial GTX endpoint:

        translate.googleapis.com/translate_a/single

    For production workloads, consider using the official
    Google Cloud Translation API instead.
    """

    name = 'google'

    URL = (
        'https://translate.google.com/'
    )

    RETRYABLE_STATUS_CODES = {
        500,
        502,
        503,
        504,
    }

    def __init__(
        self,
        source_language: str = 'ru',
        target_language: str = 'en',
        *,
        max_concurrent: int = 2,
        requests_per_second: float = 1.0,
        max_retries: int = 2,
        timeout: float = 60.0,
    ):
        super().__init__(
            max_concurrent=max_concurrent,
            requests_per_second=requests_per_second,
            max_retries=max_retries,
            timeout=timeout,
        )

        self.source_language = (
            source_language
        )

        self.target_language = (
            target_language
        )

        self.logger = logging.getLogger(
            'translator.google'
        )

    async def translate(
        self,
        text: str,
    ) -> str:

        if not text or not text.strip():
            return text

        params = [
            ('client', 'gtx'),
            ('sl', self.source_language),
            ('tl', self.target_language),
            ('dt', 't'),
            ('ie', 'UTF-8'),
            ('oe', 'UTF-8'),
            ('q', text),
        ]

        for attempt in range(
            1,
            self.max_retries + 1,
        ):
            try:
                await self._before_request()

                async with self.semaphore:

                    self.logger.debug(
                        'Google request '
                        'attempt=%s chars=%s',
                        attempt,
                        len(text),
                    )

                    response = (
                        await self.client.get(
                            self.URL,
                            params=params,
                        )
                    )

                status = response.status_code

                # ------------------------------
                # 429
                # ------------------------------

                if status == 429:

                    if (
                        attempt
                        >= self.max_retries
                    ):
                        raise TranslationError(
                            'Google rate limit'
                        )

                    delay = (
                        self._get_retry_delay(
                            response,
                            attempt,
                            rate_limit=True,
                        )
                    )

                    await self._set_cooldown(
                        delay
                    )

                    self.logger.warning(
                        'Google HTTP 429. '
                        'Cooldown %.1fs '
                        '(attempt %s/%s)',
                        delay,
                        attempt,
                        self.max_retries,
                    )

                    continue

                # ------------------------------
                # 5xx
                # ------------------------------

                if status in (
                    self.RETRYABLE_STATUS_CODES
                ):

                    if (
                        attempt
                        >= self.max_retries
                    ):
                        raise TranslationError(
                            f'Google HTTP {status}'
                        )

                    delay = (
                        self._get_retry_delay(
                            response,
                            attempt,
                            rate_limit=False,
                        )
                    )

                    self.logger.warning(
                        'Google HTTP %s. '
                        'Retry %.1fs '
                        '(attempt %s/%s)',
                        status,
                        delay,
                        attempt,
                        self.max_retries,
                    )

                    await asyncio.sleep(
                        delay
                    )

                    continue

                response.raise_for_status()

                try:
                    result = response.text
                    data = response.json()

                except ValueError as exc:
                    raise TranslationError(
                        'Google returned invalid JSON'
                    ) from exc

                translated = (
                    self._parse_response(data)
                )

                if not translated:
                    raise TranslationError(
                        'Google returned empty '
                        'translation'
                    )

                return translated

            except httpx.TimeoutException as exc:

                if (
                    attempt
                    >= self.max_retries
                ):
                    raise TranslationError(
                        f'Google timeout: {exc}'
                    ) from exc

                delay = (
                    self._get_retry_delay(
                        None,
                        attempt,
                        rate_limit=False,
                    )
                )

                self.logger.warning(
                    'Google timeout. '
                    'Retry %.1fs '
                    '(attempt %s/%s)',
                    delay,
                    attempt,
                    self.max_retries,
                )

                await asyncio.sleep(
                    delay
                )

            except httpx.NetworkError as exc:

                if (
                    attempt
                    >= self.max_retries
                ):
                    raise TranslationError(
                        f'Google network error: {exc}'
                    ) from exc

                delay = (
                    self._get_retry_delay(
                        None,
                        attempt,
                        rate_limit=False,
                    )
                )

                self.logger.warning(
                    'Google network error. '
                    'Retry %.1fs '
                    '(attempt %s/%s)',
                    delay,
                    attempt,
                    self.max_retries,
                )

                await asyncio.sleep(
                    delay
                )

            except TranslationError:
                raise

            except httpx.HTTPStatusError as exc:
                raise TranslationError(
                    f'Google HTTP '
                    f'{exc.response.status_code}'
                ) from exc

            except Exception as exc:
                raise TranslationError(
                    f'Google unexpected error: {exc}'
                ) from exc

        raise TranslationError(
            'Google translation failed'
        )

    @staticmethod
    def _parse_response(data) -> str:

        if not isinstance(data, list):
            raise TranslationError(
                'Unexpected Google response'
            )

        if not data or not data[0]:
            raise TranslationError(
                'Empty Google response'
            )

        result = []

        for item in data[0]:

            if (
                isinstance(item, list)
                and item
                and isinstance(
                    item[0],
                    str,
                )
                and item[0]
            ):
                result.append(item[0])

        return "".join(result)


# ============================================================
# DeepL
# ============================================================


class DeepLTranslator(
    HTTPTranslationBackend
):
    """
    DeepL API backend.

    Free:
        https://api-free.deepl.com

    Pro:
        https://api.deepl.com

    The API key is read from DEEPL_API_KEY unless explicitly
    passed to the constructor.
    """

    name = 'deepl'

    def __init__(
        self,
        api_key: Optional[str] = None,
        source_language: Optional[str] = 'RU',
        target_language: str = 'EN',
        *,
        free: bool = True,
        max_concurrent: int = 2,
        requests_per_second: float = 1.0,
        max_retries: int = 2,
        timeout: float = 60.0,
    ):
        super().__init__(
            max_concurrent=max_concurrent,
            requests_per_second=requests_per_second,
            max_retries=max_retries,
            timeout=timeout,
        )

        self.api_key = (
            api_key
            or os.getenv('DEEPL_API_KEY')
        )

        if not self.api_key:
            raise ValueError(
                'DeepL API key is required. '
                'Set DEEPL_API_KEY or pass '
                'api_key=...'
            )

        self.source_language = (
            source_language.upper()
            if source_language
            else None
        )

        self.target_language = (
            target_language.upper()
        )

        if free:
            self.base_url = (
                'https://api-free.deepl.com'
            )
        else:
            self.base_url = (
                'https://api.deepl.com'
            )

        self.url = (
            f'{self.base_url}/v2/translate'
        )

        # DeepL authentication is done using
        # the Authorization header.
        self.client.headers.update({
            'Authorization': (
                f'DeepL-Auth-Key '
                f'{self.api_key}'
            ),
            'Content-Type': (
                'application/json'
            ),
        })

        self.logger = logging.getLogger(
            'translator.deepl'
        )

    async def translate(
        self,
        text: str,
    ) -> str:

        if not text or not text.strip():
            return text

        payload = {
            'text': [text],
            'target_lang': (
                self.target_language
            ),
        }

        if self.source_language:
            payload['source_lang'] = (
                self.source_language
            )

        for attempt in range(
            1,
            self.max_retries + 1,
        ):
            try:
                await self._before_request()

                async with self.semaphore:

                    self.logger.debug(
                        'DeepL request '
                        'attempt=%s chars=%s',
                        attempt,
                        len(text),
                    )

                    response = (
                        await self.client.post(
                            self.url,
                            json=payload,
                        )
                    )

                status = response.status_code

                # ------------------------------
                # Rate limit
                # ------------------------------

                if status == 429:

                    if (
                        attempt
                        >= self.max_retries
                    ):
                        raise TranslationError(
                            'DeepL rate limit'
                        )

                    delay = (
                        self._get_retry_delay(
                            response,
                            attempt,
                            rate_limit=True,
                        )
                    )

                    await self._set_cooldown(
                        delay
                    )

                    self.logger.warning(
                        'DeepL HTTP 429. '
                        'Cooldown %.1fs '
                        '(attempt %s/%s)',
                        delay,
                        attempt,
                        self.max_retries,
                    )

                    continue

                # ------------------------------
                # Temporary errors
                # ------------------------------

                if status in {
                    500,
                    502,
                    503,
                    504,
                }:

                    if (
                        attempt
                        >= self.max_retries
                    ):
                        raise TranslationError(
                            f'DeepL HTTP {status}'
                        )

                    delay = (
                        self._get_retry_delay(
                            response,
                            attempt,
                            rate_limit=False,
                        )
                    )

                    self.logger.warning(
                        'DeepL HTTP %s. '
                        'Retry %.1fs '
                        '(attempt %s/%s)',
                        status,
                        delay,
                        attempt,
                        self.max_retries,
                    )

                    await asyncio.sleep(
                        delay
                    )

                    continue

                # ------------------------------
                # Authentication / quota /
                # bad request etc.
                # ------------------------------

                if status >= 400:

                    # Do not retry authentication,
                    # invalid request, quota etc.
                    try:
                        error_data = (
                            response.json()
                        )

                        message = (
                            error_data.get(
                                'message'
                            )
                        )

                    except ValueError:
                        message = None

                    if message:
                        raise TranslationError(
                            'DeepL HTTP '
                            f'{status}: {message}'
                        )

                    raise TranslationError(
                        f'DeepL HTTP {status}'
                    )

                response.raise_for_status()

                try:
                    data = response.json()

                except ValueError as exc:
                    raise TranslationError(
                        'DeepL returned invalid JSON'
                    ) from exc

                translations = data.get(
                    'translations'
                )

                if not translations:
                    raise TranslationError(
                        'DeepL returned empty '
                        'translation'
                    )

                translated = translations[0].get(
                    'text'
                )

                if not translated:
                    raise TranslationError(
                        'DeepL returned empty text'
                    )

                return translated

            except httpx.TimeoutException as exc:

                if (
                    attempt
                    >= self.max_retries
                ):
                    raise TranslationError(
                        f'DeepL timeout: {exc}'
                    ) from exc

                delay = (
                    self._get_retry_delay(
                        None,
                        attempt,
                        rate_limit=False,
                    )
                )

                self.logger.warning(
                    'DeepL timeout. '
                    'Retry %.1fs '
                    '(attempt %s/%s)',
                    delay,
                    attempt,
                    self.max_retries,
                )

                await asyncio.sleep(
                    delay
                )

            except httpx.NetworkError as exc:

                if (
                    attempt
                    >= self.max_retries
                ):
                    raise TranslationError(
                        f'DeepL network error: {exc}'
                    ) from exc

                delay = (
                    self._get_retry_delay(
                        None,
                        attempt,
                        rate_limit=False,
                    )
                )

                self.logger.warning(
                    'DeepL network error. '
                    'Retry %.1fs '
                    '(attempt %s/%s)',
                    delay,
                    attempt,
                    self.max_retries,
                )

                await asyncio.sleep(
                    delay
                )

            except TranslationError:
                raise

            except httpx.HTTPStatusError as exc:
                raise TranslationError(
                    f'DeepL HTTP '
                    f'{exc.response.status_code}'
                ) from exc

            except Exception as exc:
                raise TranslationError(
                    f'DeepL unexpected error: {exc}'
                ) from exc

        raise TranslationError(
            'DeepL translation failed'
        )


# ============================================================
# Factory
# ============================================================


def create_translation_router(
    *,
    source_language: str = 'ru',
    target_language: str = 'en',
) -> TranslationRouter:
    """
    Creates a router with:

        1. Google GTX
        2. DeepL

    DeepL is added only when DEEPL_API_KEY exists.

    This means the application can start without a
    DeepL key and will still use Google.
    """

    translators = [
        GoogleTranslator(
            source_language=source_language,
            target_language=target_language,
            max_concurrent=1,
            requests_per_second=0.25,
            max_retries=3,
        )
    ]

    deepl_key = os.getenv(
        'DEEPL_API_KEY'
    )

    if deepl_key:
        translators.append(
            DeepLTranslator(
                api_key=deepl_key,
                source_language=(
                    source_language
                ),
                target_language=(
                    target_language
                ),
                free=True,
                max_concurrent=2,
                requests_per_second=1.0,
                max_retries=2,
            )
        )

    return TranslationRouter(
        translators
    )


# ============================================================
# Example
# ============================================================


async def main():

    router = create_translation_router(
        source_language='ru',
        target_language='en',
    )

    try:
        text = (
            'Кусочки её прежних жизней '
            'перемешались между собой.'
        )

        result = await router.translate(
            text
        )

        print(result)

    finally:
        await router.close()


if __name__ == '__main__':
    logging.basicConfig(
        level=logging.INFO,
        format=(
            '%(asctime)s | '
            '%(levelname)s | '
            '%(name)s | '
            '%(message)s'
        ),
    )

    asyncio.run(main())
