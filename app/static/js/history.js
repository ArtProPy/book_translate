const historyContainer =
    document.getElementById("history");

const refreshButton =
    document.getElementById("refreshButton");


const HISTORY_POLL_INTERVAL = 3000;

const SPEED_SAMPLES = 10;


// ---------------------------------------------------------
// Runtime statistics
// ---------------------------------------------------------

const speedHistory =
    new Map();


// ---------------------------------------------------------
// Load history
// ---------------------------------------------------------

async function loadHistory() {

    if (refreshButton) {

        refreshButton.disabled = true;
    }


    try {

        const response =
            await fetch(
                "/api/history",
                {
                    cache: "no-store"
                }
            );


        if (!response.ok) {

            throw new Error(
                `HTTP ${response.status}`
            );
        }


        const jobs =
            await response.json();


        if (
            !Array.isArray(jobs) ||
            jobs.length === 0
        ) {

            if (historyContainer) {

                historyContainer.innerHTML =
                    `
                    <div class="card border-0 shadow-sm">

                        <div class="card-body text-center py-5">

                            <div class="display-5 mb-3">
                                📚
                            </div>

                            <h2 class="h5">
                                Переводов пока нет
                            </h2>

                            <p class="text-secondary">
                                Загрузите первую книгу,
                                чтобы начать перевод.
                            </p>

                            <a
                                href="/app/staticatic"
                                class="btn btn-primary"
                            >
                                Начать перевод
                            </a>

                        </div>

                    </div>
                    `;
            }

            return;
        }


        jobs.forEach(
            updateSpeedHistory
        );


        if (historyContainer) {

            historyContainer.innerHTML =
                jobs
                    .map(createJob)
                    .join("");
        }


    } catch (error) {

        console.error(
            "History error:",
            error
        );


        if (historyContainer) {

            historyContainer.innerHTML =
                `
                <div
                    class="alert alert-danger"
                    role="alert"
                >

                    <div class="fw-bold">
                        Не удалось загрузить историю.
                    </div>

                    <div class="mt-2">
                        ${escapeHtml(error.message)}
                    </div>

                </div>
                `;
        }

    } finally {

        if (refreshButton) {

            refreshButton.disabled = false;
        }
    }
}


// ---------------------------------------------------------
// Speed
// ---------------------------------------------------------

function updateSpeedHistory(job) {

    if (!job || !job.id) {
        return;
    }


    const completed =
        Number(
            job.completed_blocks
        ) || 0;


    const now =
        Date.now();


    let state =
        speedHistory.get(
            job.id
        );


    if (!state) {

        speedHistory.set(
            job.id,
            {
                completed,
                time: now,
                samples: []
            }
        );

        return;
    }


    const deltaBlocks =
        completed -
        state.completed;


    const deltaSeconds =
        (
            now -
            state.time
        ) / 1000;


    if (
        deltaBlocks > 0 &&
        deltaSeconds > 0
    ) {

        const speed =
            deltaBlocks /
            deltaSeconds;


        if (
            Number.isFinite(speed) &&
            speed > 0
        ) {

            state.samples.push(
                speed
            );


            if (
                state.samples.length >
                SPEED_SAMPLES
            ) {

                state.samples.shift();
            }
        }
    }


    state.completed =
        completed;

    state.time =
        now;
}


function getAverageSpeed(
    jobId
) {

    const state =
        speedHistory.get(
            jobId
        );


    if (
        !state ||
        !state.samples.length
    ) {

        return null;
    }


    const samples =
        state.samples;


    const sum =
        samples.reduce(
            (
                total,
                value
            ) => total + value,
            0
        );


    return (
        sum /
        samples.length
    );
}


// ---------------------------------------------------------
// ETA
// ---------------------------------------------------------

function getRemainingTimeText(
    job
) {

    const total =
        Number(
            job.total_blocks
        ) || 0;


    const completed =
        Number(
            job.completed_blocks
        ) || 0;


    const remaining =
        Math.max(
            0,
            total - completed
        );


    if (remaining <= 0) {

        return "завершается...";
    }


    const speed =
        getAverageSpeed(
            job.id
        );


    if (
        !speed ||
        speed <= 0 ||
        !Number.isFinite(speed)
    ) {

        return "рассчитывается...";
    }


    const seconds =
        remaining /
        speed;


    return formatDuration(
        seconds
    );
}


function formatDuration(
    totalSeconds
) {

    let seconds =
        Math.max(
            0,
            Math.round(
                totalSeconds
            )
        );


    if (
        !Number.isFinite(seconds)
    ) {

        return "рассчитывается...";
    }


    if (seconds < 60) {

        return "менее минуты";
    }


    const days =
        Math.floor(
            seconds / 86400
        );

    seconds %= 86400;


    const hours =
        Math.floor(
            seconds / 3600
        );

    seconds %= 3600;


    const minutes =
        Math.floor(
            seconds / 60
        );


    if (days > 0) {

        return (
            `${days} д ` +
            `${hours} ч`
        );
    }


    if (hours > 0) {

        return (
            `${hours} ч ` +
            `${minutes} мин`
        );
    }


    return `${minutes} мин`;
}


// ---------------------------------------------------------
// Job card
// ---------------------------------------------------------

function createJob(job) {

    const progress =
        Math.min(
            100,
            Math.max(
                0,
                Number(job.progress) || 0
            )
        );


    const completedBlocks =
        Number(
            job.completed_blocks
        ) || 0;


    const totalBlocks =
        Number(
            job.total_blocks
        ) || 0;


    const status =
        getStatusInfo(
            job.status
        );


    let controls = "";


    if (
        job.status === "processing" ||
        job.status === "queued"
    ) {

        controls =
            `
            <button
                type="button"
                class="btn btn-warning"
                data-action="pause"
                data-job-id="${escapeAttribute(job.id)}"
            >
                ⏸ Остановить
            </button>
            `;
    }


    if (
        job.status === "paused"
    ) {

        controls =
            `
            <button
                type="button"
                class="btn btn-success"
                data-action="resume"
                data-job-id="${escapeAttribute(job.id)}"
            >
                ▶ Продолжить
            </button>
            `;
    }


    let readerButtons = "";


    if (job.original_reader_url) {

        readerButtons +=
            `
            <a
                href="${escapeAttribute(job.original_reader_url)}"
                class="btn btn-outline-primary"
            >
                📖 Оригинал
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
                href="${escapeAttribute(job.translated_reader_url)}"
                class="btn btn-primary"
            >
                📖 Читать перевод
            </a>
            `;
    }


    if (
        job.status === "completed" &&
        job.download_url
    ) {

        readerButtons +=
            `
            <a
                href="${escapeAttribute(job.download_url)}"
                class="btn btn-success"
            >
                ⬇ Скачать FB2
            </a>
            `;
    }


    let estimate = "";


    if (
        job.status === "processing"
    ) {

        estimate =
            `
            <div class="small text-secondary mt-2">
                ⏱ Осталось примерно:
                <strong>
                    ${escapeHtml(
                        getRemainingTimeText(job)
                    )}
                </strong>
            </div>
            `;
    }


    if (
        job.status === "queued"
    ) {

        estimate =
            `
            <div class="small text-secondary mt-2">
                ⏱ Ожидание запуска.
            </div>
            `;
    }


    if (
        job.status === "finishing"
    ) {

        estimate =
            `
            <div class="small text-primary mt-2">
                ⏳ Формируется итоговый FB2...
            </div>
            `;
    }


    if (
        job.status === "paused"
    ) {

        estimate =
            `
            <div class="small text-secondary mt-2">
                ⏸ Перевод остановлен.
            </div>
            `;
    }


    if (
        job.status === "completed"
    ) {

        estimate =
            `
            <div class="small text-success mt-2">
                ✓ Перевод завершён
            </div>
            `;
    }


    if (
        job.status === "failed"
    ) {

        estimate =
            `
            <div class="small text-danger mt-2">
                ✕ Перевод завершился с ошибкой.
            </div>
            `;
    }


    return `
        <div class="card job-card shadow-sm mb-3">

            <div class="card-body p-4">

                <div class="d-flex
                            justify-content-between
                            align-items-start
                            gap-3">

                    <div class="flex-grow-1">

                        <div class="filename fw-bold fs-5">
                            ${escapeHtml(job.filename)}
                        </div>

                        <div class="small text-secondary mt-1">
                            Создано:
                            ${formatDate(job.created_at)}
                        </div>

                    </div>

                    <span
                        class="badge text-bg-${status.color}"
                    >
                        ${status.text}
                    </span>

                </div>


                <div class="mt-4">

                    <div class="d-flex
                                justify-content-between
                                small
                                mb-2">

                        <span>
                            Прогресс
                        </span>

                        <strong>
                            ${progress}%
                        </strong>

                    </div>


                    <div
                        class="progress"
                        role="progressbar"
                        aria-valuenow="${progress}"
                        aria-valuemin="0"
                        aria-valuemax="100"
                    >

                        <div
                            class="progress-bar
                                   ${status.progressClass}"
                            style="width: ${progress}%"
                        ></div>

                    </div>


                    <div class="small text-secondary mt-2">

                        Обработано:
                        ${completedBlocks}
                        /
                        ${totalBlocks}
                        блоков

                    </div>

                </div>


                ${estimate}


                ${
                    readerButtons
                        ?
                        `
                        <div class="reader-buttons mt-4">
                            ${readerButtons}
                        </div>
                        `
                        :
                        ""
                }


                ${
                    controls
                        ?
                        `
                        <div class="job-actions mt-3">
                            ${controls}
                        </div>
                        `
                        :
                        ""
                }

            </div>

        </div>
    `;
}


// ---------------------------------------------------------
// Status
// ---------------------------------------------------------

function getStatusInfo(
    status
) {

    const statuses = {

        queued: {
            text: "В очереди",
            color: "secondary",
            progressClass: ""
        },

        processing: {
            text: "Переводится",
            color: "primary",
            progressClass:
                "progress-bar-striped progress-bar-animated"
        },

        finishing: {
            text: "Завершается",
            color: "info",
            progressClass:
                "progress-bar-striped progress-bar-animated"
        },

        paused: {
            text: "Остановлен",
            color: "warning",
            progressClass:
                "bg-warning"
        },

        completed: {
            text: "Завершён",
            color: "success",
            progressClass:
                "bg-success"
        },

        failed: {
            text: "Ошибка",
            color: "danger",
            progressClass:
                "bg-danger"
        }
    };


    return (
        statuses[status] ||
        {
            text: "Неизвестно",
            color: "secondary",
            progressClass: ""
        }
    );
}


// ---------------------------------------------------------
// Date
// ---------------------------------------------------------

function formatDate(
    value
) {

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


// ---------------------------------------------------------
// Escape
// ---------------------------------------------------------

function escapeHtml(
    text
) {

    const div =
        document.createElement(
            "div"
        );

    div.textContent =
        text ?? "";

    return div.innerHTML;
}


function escapeAttribute(
    text
) {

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


// ---------------------------------------------------------
// Actions
// ---------------------------------------------------------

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


        if (
            action === "pause"
        ) {

            pauseJob(jobId);
        }


        if (
            action === "resume"
        ) {

            resumeJob(jobId);
        }
    }
);


// ---------------------------------------------------------
// Pause
// ---------------------------------------------------------

async function pauseJob(
    jobId
) {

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

        alert(
            error.message
        );
    }
}


// ---------------------------------------------------------
// Resume
// ---------------------------------------------------------

async function resumeJob(
    jobId
) {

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

        alert(
            error.message
        );
    }
}


// ---------------------------------------------------------
// Refresh button
// ---------------------------------------------------------

if (refreshButton) {

    refreshButton.addEventListener(
        "click",
        loadHistory
    );
}


// ---------------------------------------------------------
// Start
// ---------------------------------------------------------

if (historyContainer) {

    // Initial load (fallback)
    loadHistory();

    // Start polling as a fallback; will be paused when WS connects.
    const pollInterval = setInterval(
        loadHistory,
        HISTORY_POLL_INTERVAL
    );

    // WebSocket setup for live updates
    (function startHistoryWS() {
        let backoff = 1000; // 1s
        let ws = null;
        let connected = false;

        function connect() {
            const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
            const url = `${protocol}//${location.host}/ws/history`;
            ws = new WebSocket(url);

            ws.addEventListener('open', () => {
                console.debug('History WS connected');
                connected = true;
                backoff = 1000; // reset backoff
                // stop polling when WS is active
                clearInterval(pollInterval);
            });

            ws.addEventListener('message', (ev) => {
                try {
                    const msg = JSON.parse(ev.data);

                    if (msg.type === 'snapshot') {
                        const jobs = msg.data || [];
                        jobs.forEach(updateSpeedHistory);
                        historyContainer.innerHTML = jobs.map(createJob).join('');
                    } else if (msg.type === 'update') {
                        const job = msg.data;
                        if (!job) return;
                        updateSpeedHistory(job);

                        // Prepend new job to the list
                        // Simple approach: re-fetch current HTML and insert new card at top
                        const html = createJob(job);
                        historyContainer.insertAdjacentHTML('afterbegin', html);
                    }
                } catch (err) {
                    console.error('WS message parse error', err);
                }
            });

            ws.addEventListener('close', () => {
                console.warn('History WS closed');
                connected = false;
                // resume polling
                setTimeout(() => {
                    if (!connected) connect();
                }, backoff);
                backoff = Math.min(backoff * 2, 30000);
            });

            ws.addEventListener('error', (e) => {
                console.error('History WS error', e);
                try { ws.close(); } catch (e) {}
            });
        }

        connect();
    })();

}