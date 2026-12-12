(() => {
  const steps = document.querySelectorAll('.sequence button');
  const moments = document.querySelectorAll('.moment');
  function choose(index) {
    steps.forEach((button, i) => button.setAttribute('aria-pressed', String(i === index)));
    moments.forEach((moment, i) => { moment.hidden = i !== index; });
  }
  steps.forEach((button, i) => button.addEventListener('click', () => choose(i)));
  document.getElementById('see-example').addEventListener('click', () => choose(0));
  document.getElementById('tour-link').addEventListener('click', () => {
    document.getElementById('full-tour').open = true;
  });
  function reveal() {
    const element = document.getElementById(location.hash.slice(1));
    const fold = element && element.closest('details.fold');
    if (fold) fold.open = true;
  }
  window.addEventListener('hashchange', reveal);
  reveal();
})();
