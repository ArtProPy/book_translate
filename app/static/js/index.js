const fileInput =
    document.getElementById("fileInput");

const filename =
    document.getElementById("filename");

const startButton =
    document.getElementById("startButton");

const progressContainer =
    document.getElementById("progressContainer");

const progress =
    document.getElementById("progress");

const progressText =
    document.getElementById("progressText");

const details =
    document.getElementById("details");

const status =
    document.getElementById("status");

const pauseButton =
    document.getElementById("pauseButton");

const resumeButton =
    document.getElementById("resumeButton");

const downloadButton =
    document.getElementById("downloadButton");


let selectedFile = null;

let jobId = null;

let pollingTimer = null;


// ---------------------------------------------------------
// File
// ---------------------------------------------------------

fileInput.addEventListener(
    "change",
    () => {

        if (
            !fileInput.files.length
        ) {

            return;
        }


        selectedFile =
            fileInput.files[0];


        filename.textContent =
            selectedFile.name;


        startButton.disabled =
            false;
    }
);


// ---------------------------------------------------------
// Start
// ---------------------------------------------------------

startButton.addEventListener(
    "click",
    startTranslation
);


async function startTranslation() {

    if (!selectedFile) {
        return;
    }


    startButton.disabled =
        true;


    progressContainer.classList.remove(
        "d-none"
    );


    downloadButton.classList.add(
        "d-none"
    );


    pauseButton.classList.add(
        "d-none"
    );


    resumeButton.classList.add(
        "d-none"
    );


    progress.classList.remove(
        "bg-success",
        "bg-danger"
    );


    showStatus(
        "Загрузка книги...",
        "info"
    );


    const formData =
        new FormData();


    formData.append(
        "file",
        selectedFile
    );


    try {

        const response =
            await fetch(
                "/translate",
                {
                    method: "POST",
                    body: formData
                }
            );


        const data =
            await response.json();


        if (!response.ok) {

            throw new Error(
                data.detail ||
                "Ошибка загрузки"
            );
        }


        jobId =
            data.job_id;


        showStatus(
            "Перевод запущен...",
            "primary"
        );


        poll();

    } catch (error) {

        showStatus(
            error.message,
            "danger"
        );


        startButton.disabled =
            false;
    }
}


// ---------------------------------------------------------
// Poll
// ---------------------------------------------------------

async function poll() {

    if (!jobId) {
        return;
    }


    try {

        const response =
            await fetch(
                `/jobs/${encodeURIComponent(jobId)}`,
                {
                    cache: "no-store"
                }
            );


        const job =
            await response.json();


        if (!response.ok) {

            throw new Error(
                job.detail ||
                "Ошибка статуса"
            );
        }


        updateUI(job);


        if (
            job.status === "completed" ||
            job.status === "failed"
        ) {

            return;
        }


        pollingTimer =
            setTimeout(
                poll,
                1000
            );

    } catch (error) {

        console.error(
            error
        );


        pollingTimer =
            setTimeout(
                poll,
                3000
            );
    }
}


// ---------------------------------------------------------
// UI
// ---------------------------------------------------------

function updateUI(
    job
) {

    const progressValue =
        Number(
            job.progress
        ) || 0;


    progress.style.width =
        `${progressValue}%`;


    progressText.textContent =
        `${progressValue}%`;


    details.textContent =
        `Обработано ${
            job.completed_blocks || 0
        } из ${
            job.total_blocks || 0
        } блоков`;


    // -----------------------------------------------------
    // Processing
    // -----------------------------------------------------

    if (
        job.status === "processing"
    ) {

        showStatus(
            "Перевод выполняется...",
            "primary"
        );


        progress.classList.add(
            "progress-bar-striped",
            "progress-bar-animated"
        );


        progress.classList.remove(
            "bg-success",
            "bg-danger"
        );


        pauseButton.classList.remove(
            "d-none"
        );


        resumeButton.classList.add(
            "d-none"
        );
    }


    // -----------------------------------------------------
    // Queued
    // -----------------------------------------------------

    if (
        job.status === "queued"
    ) {

        showStatus(
            "Ожидание...",
            "secondary"
        );


        progress.classList.remove(
            "progress-bar-animated"
        );


        pauseButton.classList.remove(
            "d-none"
        );


        resumeButton.classList.add(
            "d-none"
        );
    }


    // -----------------------------------------------------
    // Finishing
    // -----------------------------------------------------

    if (
        job.status === "finishing"
    ) {

        showStatus(
            "Формируется итоговый FB2...",
            "info"
        );


        progress.style.width =
            "100%";


        progressText.textContent =
            "100%";


        progress.classList.remove(
            "progress-bar-animated"
        );


        progress.classList.remove(
            "bg-danger"
        );


        pauseButton.classList.add(
            "d-none"
        );


        resumeButton.classList.add(
            "d-none"
        );
    }


    // -----------------------------------------------------
    // Paused
    // -----------------------------------------------------

    if (
        job.status === "paused"
    ) {

        showStatus(
            "Перевод остановлен.",
            "warning"
        );


        progress.classList.remove(
            "progress-bar-animated"
        );


        pauseButton.classList.add(
            "d-none"
        );


        resumeButton.classList.remove(
            "d-none"
        );
    }


    // -----------------------------------------------------
    // Completed
    // -----------------------------------------------------

    if (
        job.status === "completed"
    ) {

        progress.style.width =
            "100%";


        progressText.textContent =
            "100%";


        details.textContent =
            `Обработано ${
                job.total_blocks || 0
            } из ${
                job.total_blocks || 0
            } блоков`;


        progress.classList.remove(
            "progress-bar-striped",
            "progress-bar-animated"
        );


        progress.classList.remove(
            "bg-danger"
        );


        progress.classList.add(
            "bg-success"
        );


        showStatus(
            "Перевод завершён!",
            "success"
        );


        pauseButton.classList.add(
            "d-none"
        );


        resumeButton.classList.add(
            "d-none"
        );


        if (
            job.download_url
        ) {

            downloadButton.href =
                job.download_url;


            downloadButton.classList.remove(
                "d-none"
            );
        }


        startButton.disabled =
            false;
    }


    // -----------------------------------------------------
    // Failed
    // -----------------------------------------------------

    if (
        job.status === "failed"
    ) {

        showStatus(
            "Ошибка: " +
            (
                job.error ||
                "неизвестная ошибка"
            ),
            "danger"
        );


        progress.classList.remove(
            "progress-bar-striped",
            "progress-bar-animated"
        );


        progress.classList.remove(
            "bg-success"
        );


        progress.classList.add(
            "bg-danger"
        );


        pauseButton.classList.add(
            "d-none"
        );


        resumeButton.classList.add(
            "d-none"
        );


        startButton.disabled =
            false;
    }
}


// ---------------------------------------------------------
// Pause
// ---------------------------------------------------------

pauseButton.addEventListener(
    "click",
    pauseTranslation
);


async function pauseTranslation() {

    if (!jobId) {
        return;
    }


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


        await poll();

    } catch (error) {

        showStatus(
            error.message,
            "danger"
        );
    }
}


// ---------------------------------------------------------
// Resume
// ---------------------------------------------------------

resumeButton.addEventListener(
    "click",
    resumeTranslation
);


async function resumeTranslation() {

    if (!jobId) {
        return;
    }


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


        await poll();

    } catch (error) {

        showStatus(
            error.message,
            "danger"
        );
    }
}


// ---------------------------------------------------------
// Status
// ---------------------------------------------------------

function showStatus(
    message,
    type
) {

    status.textContent =
        message;


    status.className =
        `alert alert-${type} mt-4 mb-0`;


    status.classList.remove(
        "d-none"
    );
}