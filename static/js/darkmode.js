// Simple dark mode toggle saved to localStorage
const darkToggle = document.getElementById('darkToggle');
const darkClass = 'dark-mode';

function applyMode(mode) {
  if (mode === 'dark') document.body.classList.add(darkClass);
  else document.body.classList.remove(darkClass);
  if (darkToggle) darkToggle.textContent = mode === 'dark' ? 'Light' : 'Dark';
}

const saved = localStorage.getItem('pc_blog_mode') || 'light';
applyMode(saved);

if (darkToggle) {
  darkToggle.addEventListener('click', (e) => {
    e.preventDefault();
    const next = document.body.classList.contains(darkClass) ? 'light' : 'dark';
    localStorage.setItem('pc_blog_mode', next);
    applyMode(next);
  });
}
