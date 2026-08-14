const THEME_KEY = "fb2-reader-theme";

const body = document.body;

const themeToggle =
    document.getElementById(
        "themeToggle"
    );


function applyTheme(theme) {

    if (theme === "day") {

        body.classList.add(
            "theme-day"
        );

        themeToggle.textContent =
            "🌙";

        themeToggle.title =
            "Включить ночную тему";

        themeToggle.setAttribute(
            "aria-label",
            "Включить ночную тему"
        );

        return;
    }


    body.classList.remove(
        "theme-day"
    );

    themeToggle.textContent =
        "☀️";

    themeToggle.title =
        "Включить дневную тему";

    themeToggle.setAttribute(
        "aria-label",
        "Включить дневную тему"
    );
}


/*
 * По умолчанию — ночная тема.
 */

const savedTheme =
    localStorage.getItem(
        THEME_KEY
    );


if (savedTheme === "day") {

    applyTheme("day");

} else {

    applyTheme("night");

}


themeToggle.addEventListener(
    "click",
    () => {

        const isDay =
            body.classList.contains(
                "theme-day"
            );


        if (isDay) {

            applyTheme("night");

            localStorage.setItem(
                THEME_KEY,
                "night"
            );

        } else {

            applyTheme("day");

            localStorage.setItem(
                THEME_KEY,
                "day"
            );

        }

    }
);