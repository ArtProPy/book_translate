async function loadHistory() {

    const container =
        document.getElementById("history");

    try {

        console.log("LOAD HISTORY");

        const response = await fetch(
            "/api/history",
            {
                cache: "no-store"
            }
        );

        console.log(
            "RESPONSE:",
            response.status
        );

        if (!response.ok) {

            throw new Error(
                `HTTP ${response.status}`
            );
        }

        const jobs =
            await response.json();

        console.log(
            "JOBS:",
            jobs
        );

        if (
            !Array.isArray(jobs) ||
            jobs.length === 0
        ) {

            container.innerHTML =
                `
                <div class="empty">
                    Переводов пока нет.
                </div>
                `;

            return;
        }

        container.innerHTML =
            jobs
                .map(createJob)
                .join("");

    } catch (error) {

        console.error(
            "History error:",
            error
        );

        container.innerHTML =
            `
            <div class="error-box">
                Не удалось загрузить историю.
                <br><br>
                ${escapeHtml(error.message)}
            </div>
            `;
    }
}


function createJob(job) {

    const progress =
        Number(job.progress) || 0;

    const completedBlocks =
        Number(job.completed_blocks) || 0;

    const totalBlocks =
        Number(job.total_blocks) || 0;


    let controlButtons = "";


    if (
        job.status === "processing" ||
        job.status === "queued"
    ) {

        controlButtons =
            `
            <div class="buttons">

                <button
                    class="pause"
                    data-action="pause"
                    data-job-id="${escapeAttribute(job.id)}"
                >
                    Остановить
                </button>

            </div>
            `;
    }


    else if (
        job.status === "paused"
    ) {

        controlButtons =
            `
            <div class="buttons">

                <button
                    class="resume"
                    data-action="resume"
                    data-job-id="${escapeAttribute(job.id)}"
                >
                    Продолжить
                </button>

            </div>
            `;
    }


    let readerButtons = "";


    if (job.original_reader_url) {

        readerButtons +=
            `
            <a
                class="action-button reader-button"
                href="${escapeAttribute(job.original_reader_url)}"
            >
                📖 Читать оригинал
            </a>
            `;
    }


    if (
        job.status === "completed" &&
        job.translated_reader_url
    ) {

        readerButtons +=
            `
            <a
                class="action-button reader-button"
                href="${escapeAttribute(job.translated_reader_url)}"
            >
                📖 Читать перевод
            </a>
            `;
    }


    if (readerButtons) {

        readerButtons =
            `
            <div class="reader-buttons">
                ${readerButtons}
            </div>
            `;
    }


    let download = "";


    if (
        job.status === "completed" &&
        job.download_url
    ) {

        download =
            `
            <div class="download-wrapper">

                <a
                    class="action-button download"
                    href="${escapeAttribute(job.download_url)}"
                >
                    Скачать FB2
                </a>

            </div>
            `;
    }


    let statusClass = "";


    if (job.status === "completed") {
        statusClass = "completed";
    }


    if (job.status === "failed") {
        statusClass = "failed";
    }


    let estimate = "";


    if (
        job.status === "processing" ||
        job.status === "queued"
    ) {

        estimate =
            `
            <div
                class="estimate"
                data-job-id="${escapeAttribute(job.id)}"
            >
                Оценка времени: рассчитывается...
            </div>
            `;
    }


    const safeProgress =
        Math.min(
            100,
            Math.max(
                0,
                progress
            )
        );


    return `
        <div class="job">

            <div class="filename">
                ${escapeHtml(job.filename)}
            </div>

            <div class="status ${statusClass}">

                Статус:
                ${statusText(job.status)}

                <br>

                Обработано:
                ${completedBlocks}
                /
                ${totalBlocks}
                блоков

                <br>

                Прогресс:
                ${progress}%

                <br>

                Создано:
                ${formatDate(job.created_at)}

            </div>

            <div class="progress">

                <div
                    class="bar"
                    style="width: ${safeProgress}%"
                ></div>

            </div>

            ${estimate}

            ${readerButtons}

            ${controlButtons}

            ${download}

        </div>
    `;
}


async function pauseJob(jobId) {

    try {

        const response =
            await fetch(
                `/jobs/${encodeURIComponent(jobId)}/pause`,
                {
                    method: "POST"
                }
            );


        const data =
            await response.json();


        if (!response.ok) {

            throw new Error(
                data.detail ||
                "Не удалось остановить перевод."
            );
        }


        await loadHistory();

    } catch (error) {

        console.error(error);

        alert(error.message);
    }
}


async function resumeJob(jobId) {

    try {

        const response =
            await fetch(
                `/jobs/${encodeURIComponent(jobId)}/resume`,
                {
                    method: "POST"
                }
            );


        const data =
            await response.json();


        if (!response.ok) {

            throw new Error(
                data.detail ||
                "Не удалось продолжить перевод."
            );
        }


        await loadHistory();

    } catch (error) {

        console.error(error);

        alert(error.message);
    }
}


function statusText(status) {

    const statuses = {

        queued:
            "в очереди",

        processing:
            "переводится",

        paused:
            "остановлен",

        completed:
            "завершён",

        failed:
            "ошибка"
    };


    return (
        statuses[status] ||
        status ||
        "неизвестно"
    );
}


function formatDate(value) {

    if (!value) {
        return "—";
    }


    const date =
        new Date(value);


    if (
        Number.isNaN(
            date.getTime()
        )
    ) {

        return "—";
    }


    return date.toLocaleString(
        "ru-RU"
    );
}


function escapeHtml(text) {

    const div =
        document.createElement("div");

    div.textContent =
        text ?? "";

    return div.innerHTML;
}


function escapeAttribute(text) {

    return String(
        text ?? ""
    )
        .replace(
            /&/g,
            "&amp;"
        )
        .replace(
            /"/g,
            "&quot;"
        )
        .replace(
            /'/g,
            "&#039;"
        )
        .replace(
            /</g,
            "&lt;"
        )
        .replace(
            />/g,
            "&gt;"
        );
}


/*
 * Обработчик кнопок.
 *
 * Кнопки создаются динамически через createJob(),
 * поэтому обработчик ставим на document.
 */

document.addEventListener(
    "click",
    function (event) {

        const button =
            event.target.closest(
                "button[data-action]"
            );


        if (!button) {
            return;
        }


        const jobId =
            button.dataset.jobId;

        const action =
            button.dataset.action;


        if (action === "pause") {

            pauseJob(jobId);

        }


        if (action === "resume") {

            resumeJob(jobId);

        }
    }
);


/*
 * Первая загрузка.
 */

loadHistory();


/*
 * Обновление истории
 * каждые 3 секунды.
 */

setInterval(
    loadHistory,
    3000
);
