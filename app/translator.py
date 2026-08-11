import asyncio
import logging
from typing import List

import httpx


class TranslationError(Exception):
    pass


class GoogleTranslator:

    URL = (
        "https://translate.googleapis.com/"
        "translate_a/single"
    )

    def __init__(
        self,
        source_language: str = "ru",
        target_language: str = "en",
        job_id: str = "",
    ):

        self.source_language = (
            source_language
        )

        self.target_language = (
            target_language
        )

        self.job_id = job_id

        self.logger = logging.getLogger(
            f"job.{job_id}"
        )

    async def translate(
        self,
        text: str,
    ) -> str:

        if not text.strip():
            return text

        params = [
            ("client", "gtx"),
            (
                "sl",
                self.source_language,
            ),
            (
                "tl",
                self.target_language,
            ),
            ("dt", "t"),
            ("q", text),
        ]

        for attempt in range(3):

            try:

                self.logger.debug(
                    "Sending translation request "
                    "(%d chars)",
                    len(text),
                )

                async with httpx.AsyncClient(
                    timeout=60,
                    follow_redirects=True,
                ) as client:

                    response = await client.get(
                        self.URL,
                        params=params,
                    )

                if response.status_code == 429:

                    self.logger.warning(
                        "Rate limit received"
                    )

                    if attempt < 2:

                        delay = 2 ** (
                            attempt + 1
                        )

                        self.logger.info(
                            "Retrying in %s seconds",
                            delay,
                        )

                        await asyncio.sleep(
                            delay
                        )

                        continue

                    raise TranslationError(
                        "Google Translate "
                        "rate limit exceeded."
                    )

                response.raise_for_status()

                data = response.json()

                if (
                    not data
                    or not data[0]
                ):

                    raise TranslationError(
                        "Empty translation response."
                    )

                translated_parts = []

                for item in data[0]:

                    if (
                        item
                        and len(item) > 0
                        and item[0]
                    ):

                        translated_parts.append(
                            item[0]
                        )

                translated = "".join(
                    translated_parts
                )

                if not translated:

                    raise TranslationError(
                        "Empty translation result."
                    )

                self.logger.debug(
                    "Translation received "
                    "(%d chars)",
                    len(translated),
                )

                return translated

            except httpx.HTTPError as exc:

                self.logger.warning(
                    "HTTP error: %s",
                    exc,
                )

                if attempt < 2:

                    delay = 2 ** (
                        attempt + 1
                    )

                    await asyncio.sleep(
                        delay
                    )

                    continue

                raise TranslationError(
                    str(exc)
                ) from exc

        raise TranslationError(
            "Translation failed."
        )

    async def translate_batch(
        self,
        texts: List[str],
    ) -> List[str]:

        results = []

        for index, text in enumerate(
            texts,
            start=1,
        ):

            self.logger.debug(
                "Batch item %d/%d",
                index,
                len(texts),
            )

            result = await self.translate(
                text
            )

            results.append(result)

            # Небольшая пауза между запросами.
            await asyncio.sleep(0.15)

        return results