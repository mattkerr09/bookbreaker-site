(function () {
  'use strict';

  document.addEventListener?.('click', event => {
    if (typeof window.plausible !== 'function') return;
    const link = event.target?.closest?.('a[href]');
    if (!link) return;

    try {
      const url = new URL(link.href);
      if (url.protocol !== 'https:' && url.protocol !== 'http:') return;
      const { pathname } = url;
      const isCheckout = url.hostname === 'checkout.dodopayments.com' || /\/checkout(?:\/|$)/.test(pathname);
      const name = pathname === '/dl' || pathname.startsWith('/dl/') ? 'Download' :
        pathname === '/buy' || pathname.startsWith('/buy/') || isCheckout ? 'Buy' : null;
      if (!name) return;

      const button = link.getAttribute('data-track') || link.textContent.replace(/\s+/g, ' ').trim() ||
        link.getAttribute('aria-label') || '';
      const options = { props: { page: location.pathname, button } };
      const target = link.target || document.querySelector('base[target]')?.target || '_self';
      if (name !== 'Buy' || target.toLowerCase() !== '_self' || !event.cancelable || event.defaultPrevented ||
          event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ||
          link.hasAttribute('download')) {
        window.plausible(name, options);
        return;
      }

      let timer;
      let finished = false;
      const go = () => {
        if (finished) return;
        finished = true;
        if (timer === undefined) return;
        clearTimeout(timer);
        location.href = url.href;
      };
      options.callback = go;
      window.plausible(name, options);
      if (!finished) {
        event.preventDefault();
        timer = setTimeout(go, 600);
      }
    } catch {
      // The browser can still follow the link if analytics fails.
    }
  }, true);

  const menu = document.querySelector('.home-menu');
  if (!menu) return;
  const checker = document.getElementById('free-checker');
  const player = document.getElementById('home-player');

  if (window.StreakChecker) {
    window.StreakChecker.mount(checker, true);
    document.querySelectorAll('[data-focus-checker]').forEach(link => {
      link.addEventListener('click', event => {
        if (event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
        event.preventDefault();
        if (location.hash !== link.hash) history.pushState(null, '', link.hash);
        player.focus({ preventScroll: true });
        checker.scrollIntoView({ block: 'start' });
      });
    });
  }

  menu.addEventListener('click', event => {
    if (event.target.closest('a')) menu.open = false;
  });
  menu.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || !menu.open) return;
    menu.open = false;
    menu.querySelector('summary').focus();
  });

  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  function setMotion() {
    document.documentElement.classList.toggle('home-motion', !reduce.matches);
  }
  setMotion();
  reduce.addEventListener('change', setMotion);
  if (!('IntersectionObserver' in window)) return;

  function countUp(node) {
    const finalValue = node.textContent;
    const number = Number(node.dataset.count);
    const suffix = finalValue.slice(node.dataset.count.length);
    const start = performance.now();
    function frame(now) {
      const progress = Math.min(1, (now - start) / 650);
      if (progress === 1 || reduce.matches) {
        node.textContent = finalValue;
        return;
      }
      node.textContent = Math.round(number * (1 - (1 - progress) ** 3)) + suffix;
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting || reduce.matches) continue;
      observer.unobserve(entry.target);
      if (entry.target.matches('[data-count]')) countUp(entry.target);
      else entry.target.classList.add('home-in');
    }
  }, { threshold: 0.12 });
  document.querySelectorAll('.reveal, [data-count]').forEach(node => observer.observe(node));
})();
