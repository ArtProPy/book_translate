from pathlib import Path


def test_build_translated_fb2(
    tmp_path,
):

    from app.fb2 import (
        build_translated_fb2,
    )

    input_path = (
        tmp_path / 'input.fb2'
    )

    output_path = (
        tmp_path / 'output.fb2'
    )

    input_path.write_text(
        '''<?xml version="1.0" encoding="UTF-8"?>
<FictionBook>
    <body>
        <section>
            <p>Hello</p>
            <p>World</p>
        </section>
    </body>
</FictionBook>
''',
        encoding='utf-8',
    )

    translations = [
        {
            'node_index': 0,
            'node_kind': 'p',
            'original_text': 'Hello',
            'original_hash': 'hash1',
            'translated_text': 'Привет',
        },
        {
            'node_index': 1,
            'node_kind': 'p',
            'original_text': 'World',
            'original_hash': 'hash2',
            'translated_text': 'Мир',
        },
    ]

    build_translated_fb2(
        input_path=input_path,
        output_path=output_path,
        translations=translations,
    )

    assert output_path.exists()

    content = output_path.read_text(
        encoding='utf-8'
    )

    assert 'Привет' in content

    assert 'Мир' in content