from argostranslate import package, translate


def install_language_package(from_code: str = 'ru', to_code: str = 'en') -> None:
    """Устанавливает языковую модель Argos Translate."""

    package.update_package_index()

    available_packages = package.get_available_packages()

    language_package = next(
        (
            pkg
            for pkg in available_packages
            if pkg.from_code == from_code and pkg.to_code == to_code
        ),
        None,
    )

    if language_package is None:
        raise ValueError(
            f"Модель перевода {from_code} -> {to_code} не найдена"
        )

    print(f"Устанавливаю модель {from_code} -> {to_code}...")
    package.install_from_path(language_package.download())
    print("Модель установлена.")


def translate_text(
    text: str,
    from_code: str = 'ru',
    to_code: str = 'en',
) -> str:
    """Переводит текст с одного языка на другой."""

    return translate.translate(text, from_code, to_code)


if __name__ == "__main__":
    source_language = "ru"
    target_language = "en"

    # Установить модель один раз.
    # Если модель уже установлена, эту строку можно закомментировать.
    install_language_package(source_language, target_language)

    text = "Привет! Как у тебя сегодня дела?"

    result = translate_text(
        text,
        source_language,
        target_language,
    )

    print(f"Оригинал:   {text}")
    print(f"Перевод:    {result}")
