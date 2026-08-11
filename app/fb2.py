import logging
import re
from pathlib import Path
from typing import List, Tuple

from lxml import etree

from app.database import update_job
from app.translator import GoogleTranslator


TRANSLATABLE_TAGS = {
    "book-title",
    "p",
    "subtitle",
    "annotation",
    "epigraph",
    "cite",
    "poem",
    "stanza",
    "v",
}


def local_name(
    element,
) -> str:

    if not isinstance(
        element.tag,
        str,
    ):
        return ""

    return etree.QName(
        element
    ).localname


def should_translate(
    element,
) -> bool:

    return (
        local_name(element)
        in TRANSLATABLE_TAGS
    )


def collect_text_nodes(
    root,
) -> List[Tuple[object, str]]:

    result = []

    for element in root.iter():

        if not should_translate(
            element
        ):
            continue

        if (
            element.text
            and element.text.strip()
        ):

            result.append(
                (
                    element,
                    "text",
                )
            )

        for child in element:

            if (
                child.tail
                and child.tail.strip()
            ):

                result.append(
                    (
                        child,
                        "tail",
                    )
                )

    return result


def get_text(
    node,
    kind: str,
) -> str:

    if kind == "text":
        return node.text or ""

    return node.tail or ""


def set_text(
    node,
    kind: str,
    value: str,
):

    if kind == "text":
        node.text = value

    else:
        node.tail = value


def split_text(
    text: str,
    max_chars: int = 3000,
) -> List[str]:

    """
    Разбивает большой текст на части.

    Стараемся резать по абзацам/предложениям,
    а не посреди слова.
    """

    if len(text) <= max_chars:
        return [text]

    parts = []

    # Сохраняем разделители.
    sentences = re.split(
        r"(?<=[.!?…])\s+",
        text,
    )

    current = ""

    for sentence in sentences:

        if not sentence:
            continue

        candidate = (
            f"{current} {sentence}"
            if current
            else sentence
        )

        if len(candidate) <= max_chars:

            current = candidate

        else:

            if current:
                parts.append(
                    current
                )

            if len(sentence) <= max_chars:

                current = sentence

            else:

                words = sentence.split()

                current = ""

                for word in words:

                    candidate = (
                        f"{current} {word}"
                        if current
                        else word
                    )

                    if (
                        len(candidate)
                        <= max_chars
                    ):

                        current = candidate

                    else:

                        if current:
                            parts.append(
                                current
                            )

                        current = word

    if current:
        parts.append(
            current
        )

    return parts


async def translate_fb2(
    input_path: Path,
    output_path: Path,
    translator: GoogleTranslator,
    job_id: str,
    logger: logging.Logger,
):

    logger.info(
        "Opening FB2: %s",
        input_path,
    )

    parser = etree.XMLParser(
        remove_blank_text=False,
        recover=False,
        resolve_entities=False,
    )

    tree = etree.parse(
        str(input_path),
        parser,
    )

    root = tree.getroot()

    nodes = collect_text_nodes(
        root
    )

    total_blocks = len(nodes)

    logger.info(
        "Found %d translatable text blocks",
        total_blocks,
    )

    if total_blocks == 0:

        raise ValueError(
            "No translatable text found."
        )

    update_job(
        job_id,
        total_blocks=total_blocks,
        completed_blocks=0,
        current_block=0,
    )

    for index, (
        node,
        kind,
    ) in enumerate(
        nodes,
        start=1,
    ):

        original_text = get_text(
            node,
            kind,
        )

        logger.info(
            "Translating block %d/%d "
            "(%d chars)",
            index,
            total_blocks,
            len(original_text),
        )

        try:

            chunks = split_text(
                original_text
            )

            logger.debug(
                "Block %d split into %d chunks",
                index,
                len(chunks),
            )

            translated_chunks = []

            for chunk_index, chunk in enumerate(
                chunks,
                start=1,
            ):

                logger.debug(
                    "Translating chunk %d/%d "
                    "of block %d",
                    chunk_index,
                    len(chunks),
                    index,
                )

                translated = (
                    await translator.translate(
                        chunk
                    )
                )

                translated_chunks.append(
                    translated
                )

            translated_text = " ".join(
                translated_chunks
            )

            set_text(
                node,
                kind,
                translated_text,
            )

            update_job(
                job_id,
                completed_blocks=index,
                current_block=index,
            )

            progress = (
                index / total_blocks
            ) * 100

            logger.info(
                "Completed block %d/%d "
                "(%.1f%%)",
                index,
                total_blocks,
                progress,
            )

        except Exception:

            logger.exception(
                "Failed to translate block "
                "%d/%d",
                index,
                total_blocks,
            )

            raise

    logger.info(
        "Writing translated FB2: %s",
        output_path,
    )

    tree.write(
        str(output_path),
        encoding="utf-8",
        xml_declaration=True,
        pretty_print=False,
    )

    logger.info(
        "FB2 successfully created"
    )