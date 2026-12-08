"use strict";

function initializeConversationLoading() {
    const form = document.querySelector("[data-conversation-form]");
    const submitButton = document.querySelector("[data-submit-button]");
    const submitLabel = document.querySelector("[data-submit-label]");
    const transcriptPanel = document.querySelector("[data-transcript-panel]");
    const transcriptStatus = document.querySelector("[data-transcript-status]");
    const transcriptBody = document.querySelector("[data-transcript-body]");

    if (
        !form ||
        !submitButton ||
        !submitLabel ||
        !transcriptPanel ||
        !transcriptStatus ||
        !transcriptBody
    ) {
        return;
    }

    const defaultButtonLabel = submitLabel.textContent.trim();
    const serverStatusLabel = transcriptStatus.textContent.trim();
    const serverStatusClass = transcriptStatus.className;
    const serverTranscriptNodes = Array.from(transcriptBody.childNodes);

    form.addEventListener("submit", () => {
        if (form.dataset.submitting === "true") {
            return;
        }

        form.dataset.submitting = "true";
        form.setAttribute("aria-busy", "true");
        transcriptPanel.setAttribute("aria-busy", "true");

        submitButton.disabled = true;
        submitButton.classList.add("primary-action--loading");
        submitLabel.textContent = "Generating conversation…";

        transcriptStatus.classList.remove(
            "status-label--completed",
            "status-label--failed"
        );
        transcriptStatus.classList.add("status-label--running");
        transcriptStatus.textContent = "Running";

        const loadingState = document.createElement("div");
        loadingState.className = "transcript-loading";
        loadingState.setAttribute("role", "status");
        loadingState.setAttribute("aria-live", "polite");

        const spinner = document.createElement("span");
        spinner.className = "loading-spinner";
        spinner.setAttribute("aria-hidden", "true");

        const heading = document.createElement("h3");
        heading.textContent = "Generating conversation";

        const description = document.createElement("p");
        description.textContent = (
            "The selected characters are generating the conversation."
        );

        loadingState.append(spinner, heading, description);
        transcriptBody.replaceChildren(loadingState);
    });

    window.addEventListener("pageshow", (event) => {
        if (!event.persisted) {
            return;
        }

        delete form.dataset.submitting;
        form.removeAttribute("aria-busy");
        transcriptPanel.removeAttribute("aria-busy");
        submitButton.disabled = false;
        submitButton.classList.remove("primary-action--loading");
        submitLabel.textContent = defaultButtonLabel;
        transcriptStatus.className = serverStatusClass;
        transcriptStatus.textContent = serverStatusLabel;
        transcriptBody.replaceChildren(...serverTranscriptNodes);
    });
}

initializeConversationLoading();

function initializeModelSelection() {
    const mode = document.querySelector("#copilot-selection-mode");
    const model = document.querySelector("#copilot-model");
    const tier = document.querySelector("#copilot-fusion-tier");
    if (!mode || !model || !tier) return;
    const update = () => {
        model.disabled = mode.value === "fusion";
        model.required = mode.value === "fixed";
        tier.disabled = mode.value !== "fusion";
    };
    mode.addEventListener("change", update);
    update();
}

initializeModelSelection();

function initializeScenarioSelection() {
    const scenario = document.querySelector("#scenario-id");
    const topic = document.querySelector("#topic");
    const mode = document.querySelector("#information-mode");
    const rotation = document.querySelector("#evidence-rotation");
    if (!scenario || !topic || !mode || !rotation) return;
    const update = () => {
        const selected = scenario.value !== "";
        topic.disabled = selected;
        mode.disabled = !selected;
        rotation.disabled = !selected;
        document.querySelectorAll("[data-scenario-background-for]").forEach((item) => {
            item.hidden = item.dataset.scenarioBackgroundFor !== scenario.value;
        });
    };
    scenario.addEventListener("change", update);
    update();
}

initializeScenarioSelection();
