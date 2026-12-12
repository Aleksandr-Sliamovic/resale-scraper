// Theme picker shared by all pages. Loaded in <head> (not deferred) so the theme is set before
// the page paints. Choice is "auto" (follow the OS), "light" or "dark", kept in localStorage.
(function () {
  const KEY = 'theme', root = document.documentElement;
  const media = window.matchMedia('(prefers-color-scheme: dark)');
  const choice = () => { try { return localStorage.getItem(KEY) || 'auto'; } catch (e) { return 'auto'; } };
  const apply = () => {
    const c = choice();
    root.dataset.theme = c === 'auto' ? (media.matches ? 'dark' : 'light') : c;
  };
  apply();
  media.addEventListener('change', apply);

  // Fills every <select data-theme-pick> on the page.
  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('select[data-theme-pick]').forEach(sel => {
      sel.innerHTML = '<option value="auto">Auto theme</option><option value="light">Light</option><option value="dark">Dark</option>';
      sel.value = choice();
      sel.addEventListener('change', () => {
        try { localStorage.setItem(KEY, sel.value); } catch (e) {}
        apply();
      });
    });
  });
  // Another tab changed it.
  window.addEventListener('storage', e => { if (e.key === KEY) apply(); });
})();
