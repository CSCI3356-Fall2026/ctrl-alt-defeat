(() => {
    const button = document.getElementById("add-experience");
    const total = document.getElementById("id_experiences-TOTAL_FORMS");
    const maximum = document.getElementById("id_experiences-MAX_NUM_FORMS");
    const template = document.getElementById("empty-experience");
    if (!button || !total || !maximum || !template) return;
    function updateButton() {
        button.disabled = Number(total.value) >= Number(maximum.value);
    }
    button.addEventListener("click", () => {
        if (button.disabled) return;
        const index = Number(total.value);
        const container = document.createElement("div");
        container.innerHTML = template.innerHTML.replaceAll("__prefix__", String(index));
        document.getElementById("experience-forms").append(...container.childNodes);
        total.value = index + 1;
        updateButton();
        document.getElementById(`id_experiences-${index}-company`)?.focus();
    });
    updateButton();
})();
