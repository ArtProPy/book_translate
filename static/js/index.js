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


fileInput.addEventListener(
    "change",
    () => {

        if (!fileInput.files.length) {
            return;
        }

        selectedFile = fileInput.files[0];

        filename.textContent =
            selectedFile.name;

        startButton.disabled = false;
    }
);


startButton.addEventListener(
    "click",
    startTranslation
);


async function startTranslation() {

    if (!selectedFile) {
        return;
    }

    startButton.disabled = true;

    status.className = "status";

    status.textContent =
        "Загрузка книги...";

    progressContainer.classList.remove(
        "hidden"
    );

    downloadButton.classList.add(
        "hidden"
    );

    const formData = new FormData();

    formData.append(
        "file",
        selectedFile
    );

    try {

        const response = await fetch(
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

        jobId = data.job_id;

        status.textContent =
            "Перевод запущен...";

        poll();

    } catch (error) {

        showError(
            error.message
        );

        startButton.disabled = false;
    }
}


async function poll() {

    if (!jobId) {
        return;
    }

    try {

        const response = await fetch(
            `/jobs/${encodeURIComponent(jobId)}`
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

        pollingTimer = setTimeout(
            poll,
            1000
        );

    } catch (error) {

        console.error(error);

        pollingTimer = setTimeout(
            poll,
            3000
        );
    }
}


function updateUI(job) {

    const progressValue =
        Number(job.progress) || 0;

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


    if (job.status === "processing") {

        status.className = "status";

        status.textContent =
            "Перевод выполняется...";

        pauseButton.classList.remove(
            "hidden"
        );

        resumeButton.classList.add(
            "hidden"
        );
    }


    if (job.status === "queued") {

        status.className = "status";

        status.textContent =
            "Ожидание...";

        pauseButton.classList.remove(
            "hidden"
        );

        resumeButton.classList.add(
            "hidden"
        );
    }


    if (job.status === "paused") {

        status.className = "status";

        status.textContent =
            "Перевод остановлен.";

        pauseButton.classList.add(
            "hidden"
        );

        resumeButton.classList.remove(
            "hidden"
        );
    }


    if (job.status === "completed") {

        progress.style.width = "100%";
        progressText.textContent = "100%";

        status.textContent =
            "Перевод завершён!";

        status.className =
            "status success";

        pauseButton.classList.add(
            "hidden"
        );

        resumeButton.classList.add(
            "hidden"
        );

        if (job.download_url) {

            downloadButton.href =
                job.download_url;

            downloadButton.classList.remove(
                "hidden"
            );
        }

        startButton.disabled = false;
    }


    if (job.status === "failed") {

        status.textContent =
            "Ошибка: " +
            (
                job.error ||
                "неизвестная ошибка"
            );

        status.className =
            "status error";

        pauseButton.classList.add(
            "hidden"
        );

        resumeButton.classList.add(
            "hidden"
        );

        startButton.disabled = false;
    }
}


pauseButton.addEventListener(
    "click",
    async () => {

        if (!jobId) {
            return;
        }

        try {

            const response = await fetch(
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

            showError(
                error.message
            );
        }
    }
);


resumeButton.addEventListener(
    "click",
    async () => {

        if (!jobId) {
            return;
        }

        try {

            const response = await fetch(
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

            showError(
                error.message
            );
        }
    }
);


function showError(message) {

    status.textContent = message;

    status.className =
        "status error";
}
