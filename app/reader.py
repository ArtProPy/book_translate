import html
from pathlib import Path
from urllib.parse import quote

from lxml import etree


BLOCK_TAGS = {
    "section",
    "title",
    "subtitle",
    "p",
    "epigraph",
    "cite",
    "poem",
    "stanza",
    "v",
    "empty-line",
    "annotation",
    "text-author",
    "date",
    "image",
}


def local_name(element):
    if not isinstance(element.tag, str):
        return ""

    return etree.QName(element).localname


def escape_text(text):
    return html.escape(text or "")


def image_url(
    job_id,
    book_type,
    image_id,
):
    """
    Формирует URL изображения FB2.
    """

    return (
        f"/reader/{quote(str(job_id))}/"
        f"{quote(str(book_type))}/image/"
        f"{quote(str(image_id))}"
    )


def render_inline(
    node,
    job_id,
    book_type,
):
    """
    Рендерит содержимое FB2-узла,
    сохраняя inline-форматирование.
    """

    result = []

    if node.text:
        result.append(
            escape_text(node.text)
        )

    for child in node:
        tag = local_name(child)

        content = render_inline(
            child,
            job_id,
            book_type,
        )

        if tag == "strong":
            content = (
                f"<strong>{content}</strong>"
            )

        elif tag == "emphasis":
            content = (
                f"<em>{content}</em>"
            )

        elif tag == "strikethrough":
            content = (
                f"<del>{content}</del>"
            )

        elif tag == "sub":
            content = (
                f"<sub>{content}</sub>"
            )

        elif tag == "sup":
            content = (
                f"<sup>{content}</sup>"
            )

        elif tag == "code":
            content = (
                f"<code>{content}</code>"
            )

        elif tag == "a":
            href = child.get("l:href")

            if href is None:
                href = child.get("href")

            if href:
                safe_href = html.escape(
                    href,
                    quote=True,
                )

                content = (
                    f'<a href="{safe_href}" '
                    f'target="_blank" '
                    f'rel="noopener noreferrer">'
                    f"{content}"
                    f"</a>"
                )

        elif tag == "image":
            href = (
                child.get(
                    "{http://www.w3.org/1999/xlink}href"
                )
                or child.get("l:href")
                or child.get("href")
            )

            if href:
                image_id = href.lstrip("#")

                src = image_url(
                    job_id,
                    book_type,
                    image_id,
                )

                content = (
                    '<img '
                    'class="fb2-image img-fluid" '
                    f'src="{html.escape(src, quote=True)}" '
                    'alt="">'
                )

        elif tag == "br":
            content = "<br>"

        result.append(content)

        if child.tail:
            result.append(
                escape_text(child.tail)
            )

    return "".join(result)


def render_element(
    element,
    job_id,
    book_type,
):
    """
    Преобразует FB2 element в HTML.
    """

    tag = local_name(element)

    if tag == "section":

        content = "".join(
            render_element(
                child,
                job_id,
                book_type,
            )
            for child in element
        )

        return (
            '<section class="fb2-section">'
            f"{content}"
            "</section>"
        )

    if tag == "title":

        content = render_inline(
            element,
            job_id,
            book_type,
        )

        return (
            '<h2 class="fb2-title">'
            f"{content}"
            "</h2>"
        )

    if tag == "subtitle":

        content = render_inline(
            element,
            job_id,
            book_type,
        )

        return (
            '<h3 class="fb2-subtitle">'
            f"{content}"
            "</h3>"
        )

    if tag == "p":

        content = render_inline(
            element,
            job_id,
            book_type,
        )

        return (
            '<p class="fb2-paragraph">'
            f"{content}"
            "</p>"
        )

    if tag == "annotation":

        content = "".join(
            render_element(
                child,
                job_id,
                book_type,
            )
            for child in element
        )

        return (
            '<div class="fb2-annotation">'
            f"{content}"
            "</div>"
        )

    if tag == "epigraph":

        content = "".join(
            render_element(
                child,
                job_id,
                book_type,
            )
            for child in element
        )

        return (
            '<blockquote '
            'class="fb2-epigraph">'
            f"{content}"
            "</blockquote>"
        )

    if tag == "cite":

        content = "".join(
            render_element(
                child,
                job_id,
                book_type,
            )
            for child in element
        )

        return (
            '<blockquote '
            'class="fb2-cite">'
            f"{content}"
            "</blockquote>"
        )

    if tag == "poem":

        content = "".join(
            render_element(
                child,
                job_id,
                book_type,
            )
            for child in element
        )

        return (
            '<div class="fb2-poem">'
            f"{content}"
            "</div>"
        )

    if tag == "stanza":

        content = "".join(
            render_element(
                child,
                job_id,
                book_type,
            )
            for child in element
        )

        return (
            '<div class="fb2-stanza">'
            f"{content}"
            "</div>"
        )

    if tag == "v":

        content = render_inline(
            element,
            job_id,
            book_type,
        )

        return (
            '<div class="fb2-verse">'
            f"{content}"
            "</div>"
        )

    if tag == "text-author":

        content = render_inline(
            element,
            job_id,
            book_type,
        )

        return (
            '<div class="fb2-author">'
            f"{content}"
            "</div>"
        )

    if tag == "date":

        content = render_inline(
            element,
            job_id,
            book_type,
        )

        return (
            '<div class="fb2-date">'
            f"{content}"
            "</div>"
        )

    if tag == "empty-line":
        return (
            '<div class="fb2-empty-line"></div>'
        )

    if tag == "image":

        href = (
            element.get(
                "{http://www.w3.org/1999/xlink}href"
            )
            or element.get("l:href")
            or element.get("href")
        )

        if not href:
            return ""

        image_id = href.lstrip("#")

        src = image_url(
            job_id,
            book_type,
            image_id,
        )

        return (
            '<div class="fb2-image-wrapper">'
            f'<img '
            f'class="fb2-image img-fluid" '
            f'src="{html.escape(src, quote=True)}" '
            f'alt="">'
            "</div>"
        )

    # Неизвестный контейнер:
    # сохраняем его содержимое.

    return "".join(
        render_element(
            child,
            job_id,
            book_type,
        )
        for child in element
    )


def build_reader_html(
    path: Path,
    job_id: str,
    title: str,
    book_type: str,
):
    """
    Читает FB2 и возвращает HTML-содержимое книги.

    book_type:
        original
        translated
    """

    if book_type not in {
        "original",
        "translated",
    }:
        raise ValueError(
            f"Неизвестный тип книги: {book_type}"
        )

    parser = etree.XMLParser(
        remove_blank_text=False,
        recover=False,
        resolve_entities=False,
    )

    tree = etree.parse(
        str(path),
        parser,
    )

    root = tree.getroot()

    body_parts = []

    for element in root.iter():

        if local_name(element) != "body":
            continue

        for child in element:

            body_parts.append(
                render_element(
                    child,
                    job_id,
                    book_type,
                )
            )

        break

    return "".join(body_parts)