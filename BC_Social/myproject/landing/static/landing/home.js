const filters = document.querySelector('.home-filters');
if (filters) {
    filters.hidden = false;
    filters.addEventListener('click', (event) => {
        const button = event.target.closest('button[data-filter]');
        if (!button) return;
        filters.querySelectorAll('button').forEach((item) => {
            item.setAttribute('aria-pressed', String(item === button));
        });
        document.querySelectorAll('.home-activity > section').forEach((card) => {
            card.hidden = button.dataset.filter !== 'all' && card.dataset.activity !== button.dataset.filter;
        });
    });
}

const eagle = document.querySelector('.eagle-flight');
if (eagle) {
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    let flightTimer;

    function scheduleFlight() {
        window.clearTimeout(flightTimer);
        if (reducedMotion.matches || document.hidden) return;

        // Wait 25–70 seconds before every flight, including the first one.
        const delay = 25000 + Math.random() * 45000;
        flightTimer = window.setTimeout(() => {
            eagle.classList.add('is-flying');
        }, delay);
    }

    eagle.addEventListener('animationend', (event) => {
        if (event.target !== eagle || event.animationName !== 'eagle-crossing') return;
        eagle.classList.remove('is-flying');
        scheduleFlight();
    });

    function resetFlight() {
        eagle.classList.remove('is-flying');
        scheduleFlight();
    }

    reducedMotion.addEventListener('change', resetFlight);
    document.addEventListener('visibilitychange', resetFlight);
    scheduleFlight();
}
