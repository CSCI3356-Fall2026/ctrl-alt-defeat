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
