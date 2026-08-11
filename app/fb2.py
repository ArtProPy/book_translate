import hashlib
import re
from pathlib import Path

from lxml import etree


TRANSLATABLE_TAGS = {
    'book-title',
    'p',
    'subtitle',
    'annotation',
    'epigraph',
    'cite',
    'poem',
    'stanza',
    'v',
}


def local_name(element):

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
):

    return (
        local_name(element)
        in TRANSLATABLE_TAGS
    )


def get_text(
    node,
    kind,
):

    if kind == 'text':
        return node.text or ""

    return node.tail or ""


def set_text(
    node,
    kind,
    value,
):

    if kind == 'text':
        node.text = value
    else:
        node.tail = value


def text_hash(
    text: str,
):

    return hashlib.sha256(
        text.encode('utf-8')
    ).hexdigest()


def parse_fb2(
    path: Path,
):

    parser = etree.XMLParser(
        remove_blank_text=False,
        recover=False,
        resolve_entities=False,
    )

    return etree.parse(
        str(path),
        parser,
    )


def collect_blocks(
    tree,
):

    root = tree.getroot()

    blocks = []

    node_index = 0
    block_index = 0

    for element in root.iter():

        if not should_translate(
            element
        ):
            continue

        if (
            element.text
            and element.text.strip()
        ):

            text = element.text

            blocks.append(
                {
                    'block_index': block_index,
                    'node_index': node_index,
                    'node_kind': 'text',
                    'original_text': text,
                    'original_hash': text_hash(
                        text
                    ),
                }
            )

            block_index += 1

        node_index += 1

        for child in element:

            if (
                child.tail
                and child.tail.strip()
            ):

                text = child.tail

                blocks.append(
                    {
                        'block_index': block_index,
                        'node_index': node_index,
                        'node_kind': 'tail',
                        'original_text': text,
                        'original_hash': text_hash(
                            text
                        ),
                    }
                )

                block_index += 1

            node_index += 1

    return blocks


def build_translated_fb2(
    input_path: Path,
    output_path: Path,
    translations: list,
):

    tree = parse_fb2(
        input_path
    )

    root = tree.getroot()

    node_map = {}

    node_index = 0

    # Эта логика должна полностью
    # соответствовать collect_blocks().

    for element in root.iter():

        if not should_translate(
            element
        ):
            continue

        # Текст самого элемента.

        if (
            element.text
            and element.text.strip()
        ):

            node_map[
                (
                    node_index,
                    'text',
                )
            ] = element

        node_index += 1

        # Tail дочерних элементов.

        for child in element:

            if (
                child.tail
                and child.tail.strip()
            ):

                node_map[
                    (
                        node_index,
                        'tail',
                    )
                ] = child

            node_index += 1


    # Применяем переводы.

    for translation in translations:

        key = (
            translation['node_index'],
            translation['node_kind'],
        )

        node = node_map.get(
            key
        )

        if node is None:

            raise ValueError(
                'FB2 structure changed '
                'during translation: '
                f'node={key}'
            )

        current_text = get_text(
            node,
            translation['node_kind'],
        )

        if (
            text_hash(current_text)
            != translation['original_hash']
        ):

            raise ValueError(
                'Original FB2 text changed '
                f'for node {key}.'
            )

        set_text(
            node,
            translation['node_kind'],
            translation['translated_text'],
        )


    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path = (
        output_path.with_suffix(
            '.tmp.fb2'
        )
    )

    tree.write(
        str(temporary_path),
        encoding='utf-8',
        xml_declaration=True,
        pretty_print=False,
    )

    temporary_path.replace(
        output_path
    )


def split_text(
    text: str,
    max_chars: int = 3000,
):

    if len(text) <= max_chars:
        return [text]

    sentences = re.split(
        r'(?<=[.!?…])\s+',
        text,
    )

    chunks = []
    current = ""

    for sentence in sentences:

        if not sentence:
            continue

        candidate = (
            f'{current} {sentence}'
            if current
            else sentence
        )

        if len(candidate) <= max_chars:

            current = candidate

        else:

            if current:
                chunks.append(
                    current
                )

            if len(sentence) <= max_chars:

                current = sentence

            else:

                words = sentence.split()
                current = ""

                for word in words:

                    candidate = (
                        f'{current} {word}'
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
                            chunks.append(
                                current
                            )

                        current = word

    if current:
        chunks.append(current)

    return chunks
