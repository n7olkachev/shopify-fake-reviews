/* Slide viewer for slides.html and for the one-file copy that slides.mjs writes
   (slides/shopify-fake-reviews-slides.html). One slide at a time, scaled to the window.
     → ← (or click, or swipe)   next / previous        G   all slides
     F                          full screen            #3  in the address opens slide 3
   With ?export it does nothing: the exporter wants the slides stacked at full size. No dependencies. */
(() => {
  'use strict';
  if (new URLSearchParams(location.search).has('export')) return;
  const deck = document.getElementById('deck');
  const slides = deck ? [...deck.querySelectorAll('.slide')] : [];
  if (!slides.length) return;
  const W = 1080, H = 1350, n = slides.length;
  const body = document.body;
  body.classList.add('viewer');

  // each slide sits in a frame the size of the scaled slide
  const frames = slides.map((s, k) => {
    const f = document.createElement('div');
    f.className = 'frame';
    f.dataset.k = String(k);
    s.before(f);
    f.append(s);
    return f;
  });

  const icon = d => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const bar = document.createElement('nav');
  bar.className = 'vbar';
  bar.setAttribute('aria-label', 'Slides');
  bar.innerHTML = `
    <button type="button" class="vb-b vb-prev" aria-label="Previous slide" title="Previous (←)">${icon('<path d="M15 5l-7 7 7 7"/>')}</button>
    <div class="vb-dots">${slides.map((_, k) => `<button type="button" data-k="${k}" aria-label="Slide ${k + 1}"><i></i></button>`).join('')}</div>
    <button type="button" class="vb-b vb-next" aria-label="Next slide" title="Next (→)">${icon('<path d="M9 5l7 7-7 7"/>')}</button>
    <span class="vb-n" aria-live="polite"></span>
    <span class="vb-sep"></span>
    <button type="button" class="vb-b vb-grid" aria-label="All slides" title="All slides (G)">${icon('<rect x="4" y="4" width="6.5" height="6.5" rx="1"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1"/>')}</button>
    <button type="button" class="vb-b vb-full" aria-label="Full screen" title="Full screen (F)">${icon('<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>')}</button>
    <span class="vb-hint">← → to move · G all slides · F full screen</span>`;
  body.append(bar);
  const $ = sel => bar.querySelector(sel);
  const dots = [...bar.querySelectorAll('.vb-dots button')];

  let cur = 0, grid = false;
  const clamp = k => Math.max(0, Math.min(n - 1, k));
  const fromHash = () => {
    const m = /^#(\d+)$/.exec(location.hash);
    return m ? clamp(+m[1] - 1) : 0;
  };

  function fit(s) {
    for (const f of frames) {
      f.style.width = `${W * s}px`;
      f.style.height = `${H * s}px`;
      f.firstElementChild.style.transform = `scale(${s})`;
    }
  }
  function layout() {
    const vw = innerWidth, vh = innerHeight - bar.offsetHeight;
    if (grid) {
      const small = vw < 760, pad = small ? 14 : 40, gap = small ? 14 : 28;
      const cols = Math.max(2, Math.min(6, Math.floor((vw - 2 * pad + gap) / (230 + gap))));
      deck.style.setProperty('--cols', cols);
      deck.style.setProperty('--gap', `${gap}px`);
      deck.style.setProperty('--pad', `${pad}px`);
      fit((vw - 2 * pad - (cols - 1) * gap - 12) / cols / W); // 12: room for a scrollbar
    } else {
      const m = vw < 760 ? 10 : 28;
      fit(Math.max(0.05, Math.min((vw - 2 * m) / W, (vh - 2 * m) / H)));
    }
  }
  function show() {
    frames.forEach((f, k) => {
      f.classList.toggle('on', k === cur);
      f.classList.toggle('cur', k === cur);
    });
    dots.forEach((d, k) => {
      d.classList.toggle('on', k === cur);
      d.classList.toggle('seen', k < cur);
    });
    $('.vb-n').textContent = `${cur + 1} / ${n}`;
    $('.vb-prev').disabled = cur === 0;
    $('.vb-next').disabled = cur === n - 1;
    if (location.hash !== `#${cur + 1}`) {
      try {
        history.replaceState(null, '', `#${cur + 1}`);
      } catch {
        /* some browsers refuse replaceState on file:// pages; the slide still changes */
      }
    }
  }
  function go(k) {
    const next = clamp(k);
    if (next === cur && frames[cur].classList.contains('on')) return;
    cur = next;
    show();
    if (grid) frames[cur].scrollIntoView({ block: 'nearest' });
  }
  function setGrid(on) {
    grid = on;
    body.classList.toggle('grid', grid);
    layout();
    show();
    if (grid) frames[cur].scrollIntoView({ block: 'center' });
    else deck.scrollTop = 0;
  }
  function fullScreen() {
    if (document.fullscreenElement) document.exitFullscreen?.();
    else document.documentElement.requestFullscreen?.().catch(() => {});
  }

  // controls
  bar.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    if (b.dataset.k) {
      if (grid) setGrid(false);
      go(+b.dataset.k);
    } else if (b.classList.contains('vb-prev')) go(cur - 1);
    else if (b.classList.contains('vb-next')) go(cur + 1);
    else if (b.classList.contains('vb-grid')) setGrid(!grid);
    else if (b.classList.contains('vb-full')) fullScreen();
    b.blur(); // so Space keeps meaning "next"
  });
  addEventListener('keydown', e => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const k = e.key;
    let used = true;
    if (['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'l', 'j'].includes(k)) {
      if (grid && k === ' ') setGrid(false);
      else go(cur + 1);
    } else if (['ArrowLeft', 'ArrowUp', 'PageUp', 'h', 'k'].includes(k)) go(cur - 1);
    else if (k === 'Home') go(0);
    else if (k === 'End') go(n - 1);
    else if (k === 'Enter' && grid) setGrid(false);
    else if (k === 'Escape' && grid) setGrid(false);
    else if (k === 'g' || k === 'G' || k === 'o') setGrid(!grid);
    else if (k === 'f' || k === 'F') fullScreen();
    else used = false;
    if (used) e.preventDefault();
  });
  // click: left third goes back, the rest goes forward; in the grid, open the slide
  let swiped = false;
  deck.addEventListener('click', e => {
    const f = e.target.closest('.frame');
    if (!f || swiped) return;
    if (grid) {
      cur = +f.dataset.k;
      setGrid(false);
      return;
    }
    if (String(getSelection() || '').trim()) return; // someone is selecting a quote
    const r = f.getBoundingClientRect();
    go(e.clientX - r.left < r.width / 3 ? cur - 1 : cur + 1);
  });
  // swipe on touch screens
  let x0 = null, y0 = 0;
  deck.addEventListener('pointerdown', e => {
    swiped = false;
    if (e.pointerType !== 'mouse') (x0 = e.clientX), (y0 = e.clientY);
  });
  deck.addEventListener('pointerup', e => {
    if (x0 === null || grid) return;
    const dx = e.clientX - x0, dy = e.clientY - y0;
    x0 = null;
    if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy)) {
      swiped = true;
      go(dx < 0 ? cur + 1 : cur - 1);
    }
  });
  addEventListener('hashchange', () => go(fromHash()));
  let rT;
  addEventListener('resize', () => {
    clearTimeout(rT);
    rT = setTimeout(layout, 60);
  });
  // in full screen the bar fades out when the mouse rests
  let idleT;
  const wake = () => {
    body.classList.remove('idle');
    clearTimeout(idleT);
    if (document.fullscreenElement) idleT = setTimeout(() => body.classList.add('idle'), 2200);
  };
  addEventListener('mousemove', wake);
  document.addEventListener('fullscreenchange', () => {
    body.classList.toggle('fs', !!document.fullscreenElement);
    wake();
    layout();
  });

  cur = fromHash();
  layout();
  show();
})();
