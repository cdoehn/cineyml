(() => {
  const menu = document.getElementById('menue');
  const mobile = matchMedia('(max-width:940px)');
  const field = document.getElementById('frage');
  const filter = document.getElementById('filter');
  const sum = filter.querySelector('output');
  const sections = [...document.querySelectorAll('main section')];
  const normal = text => text.toLocaleLowerCase('de-DE').normalize('NFKD').replace(/\p{M}/gu,'').replace(/ß/g,'ss');
  const entries = [...document.querySelectorAll('article')].map(entry => ({
    entry, search:normal([entry.closest('section').querySelector('h2').textContent,
                          entry.textContent, entry.dataset.terms].join(' '))
  }));

  function update() {
    const words = normal(field.value).split(/\s+/).filter(Boolean);
    let shown = 0;
    for (const {entry, search} of entries) {
      entry.hidden = !words.every(term => search.includes(term));
      if (!entry.hidden) shown++;
    }
    for (const section of sections) section.hidden = !section.querySelector('article:not([hidden])');
    sum.textContent = shown+' / '+entries.length;
    filter.querySelector('button').hidden = !words.length;
  }
  function reset() {
    field.value = '';
    update();
  }
  function adapt() {
    menu.open = !mobile.matches;
    menu.querySelector('summary').tabIndex = mobile.matches ? 0 : -1;
  }
  function visit() {
    const target = document.getElementById(location.hash.slice(1));
    if (target && target.closest('[hidden]')) {
      reset();
      target.scrollIntoView();
    }
  }
  menu.addEventListener('click', event => {
    if (mobile.matches && event.target.closest('a')) menu.open=false;
  });
  document.addEventListener('click', event => {
    const link = event.target.closest('a[href^="#"]');
    if (!link) return;
    const target = document.getElementById(link.hash.slice(1));
    if (target?.closest('[hidden]') || target?.matches('section')) reset();
  });
  mobile.addEventListener('change',adapt);
  field.addEventListener('input',update);
  filter.querySelector('button').addEventListener('click', () => {reset(); field.focus()});
  addEventListener('hashchange',visit);
  adapt();
  filter.hidden=false;
  update();
  visit();
})();
