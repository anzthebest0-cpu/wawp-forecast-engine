/* Opt-in presentation experiment. No data or forecast logic is changed. */
(() => {
  const choices = new Set(['console', 'desk', 'board']);
  const root = document.documentElement;
  const requested = new URLSearchParams(location.search).get('design');
  if (!choices.has(requested)) return;
  root.dataset.design = requested;
  root.classList.toggle('light-mode', requested === 'desk');
  document.addEventListener('DOMContentLoaded', () => {
    const picker = document.getElementById('design-concept');
    const label = document.getElementById('design-review');
    root.classList.toggle('light-mode', requested === 'desk');
    label.hidden = false;
    picker.value = requested;
    picker.addEventListener('change', () => {
      if (!choices.has(picker.value)) return;
      root.dataset.design = picker.value;
      root.classList.toggle('light-mode', picker.value === 'desk');
      const url = new URL(location.href);
      url.searchParams.set('design', picker.value);
      history.replaceState(null, '', url);
      if (typeof syncSpatialTheme === 'function') syncSpatialTheme();
    });
  });
})();
