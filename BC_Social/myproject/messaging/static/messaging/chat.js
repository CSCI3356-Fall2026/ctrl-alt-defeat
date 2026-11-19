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
