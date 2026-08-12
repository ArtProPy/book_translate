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

    Важно:
    book_type нужен для того, чтобы backend понимал,
    из какого файла брать изображение:
    original или translated.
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
            content = f"<strong>{content}</strong>"

        elif tag == "emphasis":
            content = f"<em>{content}</em>"

        elif tag == "strikethrough":
            content = f"<del>{content}</del>"

        elif tag == "sub":
            content = f"<sub>{content}</sub>"

        elif tag == "sup":
            content = f"<sup>{content}</sup>"

        elif tag == "code":
            content = f"<code>{content}</code>"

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
                    f'rel="noopener">'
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
                    f'<img '
                    f'class="fb2-image" '
                    f'src="{html.escape(src, quote=True)}" '
                    f'alt="">'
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
            '<blockquote class="fb2-epigraph">'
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
            '<blockquote class="fb2-cite">'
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
        return '<div class="fb2-empty-line"></div>'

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
            f'<img class="fb2-image" '
            f'src="{html.escape(src, quote=True)}" '
            f'alt="">'
            "</div>"
        )

    # Если это неизвестный контейнер —
    # просто сохраняем его содержимое.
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
    Строит HTML-читалку для FB2.

    book_type:
        original   — оригинальный FB2
        translated — переведённый FB2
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

    body = "".join(body_parts)

    return f"""
<!DOCTYPE html>
<html lang="ru">
<head>

<meta charset="UTF-8">

<meta
    name="viewport"
    content="width=device-width, initial-scale=1"
>

<title>{html.escape(title)}</title>

<style>

* {{
    box-sizing: border-box;
}}

html {{
    background: #e5e7eb;
}}

body {{
    margin: 0;

    color: #202124;

    background: #e5e7eb;

    font-family:
        Georgia,
        "Times New Roman",
        serif;

    line-height: 1.75;
}}

.reader-header {{
    position: sticky;

    top: 0;

    z-index: 100;

    background: rgba(
        255,
        255,
        255,
        0.96
    );

    backdrop-filter: blur(10px);

    border-bottom:
        1px solid #ddd;

    padding: 10px 20px;

    display: flex;

    align-items: center;

    justify-content: space-between;

    gap: 15px;
}}

.reader-header a {{
    color: #2563eb;

    text-decoration: none;

    font-family: Arial, sans-serif;

    font-size: 14px;
}}

.reader-header a:hover {{
    text-decoration: underline;
}}

.reader-title {{
    font-family: Arial, sans-serif;

    font-size: 14px;

    color: #555;

    overflow: hidden;

    white-space: nowrap;

    text-overflow: ellipsis;
}}

.reader {{
    max-width: 850px;

    margin: 30px auto;

    padding:
        50px
        70px;

    background: white;

    min-height: calc(100vh - 100px);

    box-shadow:
        0 3px 20px
        rgba(
            0,
            0,
            0,
            0.10
        );
}}

.fb2-section {{
    margin-bottom: 30px;
}}

.fb2-title {{
    margin:
        40px
        0
        25px;

    text-align: center;

    line-height: 1.3;

    font-size: 28px;
}}

.fb2-subtitle {{
    margin:
        30px
        0
        15px;

    line-height: 1.4;

    font-size: 21px;
}}

.fb2-paragraph {{
    margin:
        0
        0
        1em;

    text-align: justify;

    text-indent: 1.5em;
}}

.fb2-annotation {{
    margin:
        30px
        0;

    padding:
        20px 25px;

    background: #f7f7f7;

    border-left:
        4px solid #aaa;
}}

.fb2-epigraph,
.fb2-cite {{
    margin:
        25px
        40px;

    padding-left:
        20px;

    border-left:
        3px solid #bbb;

    color: #555;

    font-style: italic;
}}

.fb2-poem {{
    margin:
        30px
        20px;

    text-align: left;
}}

.fb2-stanza {{
    margin-bottom: 20px;
}}

.fb2-verse {{
    margin: 2px 0;
}}

.fb2-author {{
    margin-top: 10px;

    text-align: right;

    font-style: italic;
}}

.fb2-date {{
    margin-top: 10px;

    text-align: right;
}}

.fb2-empty-line {{
    height: 1em;
}}

.fb2-image-wrapper {{
    margin:
        30px
        0;

    text-align: center;
}}

.fb2-image {{
    max-width: 100%;

    height: auto;

    display: inline-block;
}}

a {{
    color: #2563eb;
}}

code {{
    font-family:
        Consolas,
        monospace;

    background: #f3f4f6;

    padding: 2px 5px;

    border-radius: 4px;
}}

strong {{
    font-weight: 700;
}}

em {{
    font-style: italic;
}}

del {{
    text-decoration: line-through;
}}

@media (max-width: 700px) {{

    .reader {{
        margin: 0;

        padding:
            30px
            20px;

        min-height: 100vh;

        box-shadow: none;
    }}

    .fb2-title {{
        font-size: 24px;
    }}

    .fb2-paragraph {{
        text-align: left;

        text-indent: 1.2em;
    }}

    .fb2-epigraph,
    .fb2-cite {{
        margin-left: 10px;

        margin-right: 10px;
    }}

}}

</style>

</head>

<body>

<header class="reader-header">

    <a href="/history">
        ← История
    </a>

    <div class="reader-title">
        {html.escape(title)}
    </div>

</header>

<main class="reader">

{body}

</main>

</body>
</html>
"""
