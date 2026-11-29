(() => {
    // Ask before deleting a message or conversation (works for history that refreshes live too).
    document.addEventListener("submit", event => {
        const form = event.target.closest(".msg-delete-form");
        if (form && !window.confirm(form.dataset.confirm || "Delete?")) event.preventDefault();
    });
    // New message: filter the connections list as you type.
    const filter = document.getElementById("people-filter");
    if (filter) {
        const rows = [...document.querySelectorAll("#people-list li[data-name]")];
        const none = document.getElementById("people-none");
        filter.addEventListener("input", () => {
            const query = filter.value.trim().toLowerCase();
            let shown = 0;
            for (const row of rows) {
                const match = !query || row.dataset.name.includes(query);
                row.hidden = !match;
                if (match) shown++;
            }
            if (none) none.hidden = shown > 0 || rows.length === 0;
        });
    }
})();

(() => {
    const history = document.getElementById("message-history");
    const status = document.getElementById("chat-sync-status");
    if (!history || !status) return;
    const endpoint = new URL(window.location.href);
    endpoint.searchParams.set("live", "1");
    let pending = false;
    history.scrollTop = history.scrollHeight;

    async function refresh() {
        if (document.hidden || pending) return;
        pending = true;
        try {
            const response = await fetch(endpoint, {cache: "no-store", credentials: "same-origin"});
            if (!response.ok || !response.headers.get("content-type")?.includes("application/json")) {
                throw new Error("Chat update unavailable");
            }
            const data = await response.json();
            if (String(data.last_message_id) !== history.dataset.lastMessageId || String(data.message_count) !== history.dataset.messageCount) {
                const nearBottom = history.scrollHeight - history.scrollTop - history.clientHeight < 100;
                // Replace only the history so incoming replies never erase an unfinished draft.
                history.innerHTML = data.history;
                history.dataset.lastMessageId = String(data.last_message_id);
                history.dataset.messageCount = String(data.message_count);
                if (nearBottom) history.scrollTop = history.scrollHeight;
            }
            for (const [id, html] of [["conversation-list", data.conversations], ["messaging-tabs", data.tabs]]) {
                const target = document.getElementById(id);
                if (target && target.innerHTML !== html) target.innerHTML = html;
            }
            status.textContent = "Replies update automatically.";
        } catch {
            status.textContent = "Reconnecting… Your draft is still here. You can refresh to try again.";
        } finally {
            pending = false;
        }
    }
    const timer = setInterval(refresh, 5000);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
    window.addEventListener("pagehide", () => clearInterval(timer));
    const form = document.getElementById("reply-form");
    form?.addEventListener("keydown", event => {
        if ((event.metaKey || event.ctrlKey) && event.key === "Enter" && !event.isComposing) {
            event.preventDefault();
            form.requestSubmit();
        }
    });
})();
