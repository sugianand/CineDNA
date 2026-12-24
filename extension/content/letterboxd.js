// CineDNA: adds a "Movies like this" button to Letterboxd film pages.
(() => {
  'use strict';

  const SITE = 'letterboxd';
  const NAMED_ENTITIES = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', ndash: '–', mdash: '—', hellip: '…', rsquo: '’', lsquo: '‘', lrm: '', rlm: '' };

  function decodeEntities(text) {
    return String(text).replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (whole, body) => {
      if (body[0] !== '#') {
        const named = NAMED_ENTITIES[body.toLowerCase()];
        return named === undefined ? whole : named;
      }
      const code = body[1] === 'x' || body[1] === 'X' ? parseInt(body.slice(2), 16) : parseInt(body.slice(1), 10);
      return code <= 0x10ffff ? String.fromCodePoint(code) : whole;
    });
  }

  function cleanTitle(raw) {
    return decodeEntities(raw || '')
      .replace(/[\u200e\u200f]/g, '')
      .replace(/\s+/g, ' ')
      .replace(/\s*[•|]\s*Letterboxd\s*$/i, '')
      .trim()
      .replace(/\s*\((?:18|19|20)\d{2}\)$/, '')
      .slice(0, 200);
  }

  /** Returns every schema.org node found in one ld+json block. Bad JSON gives []. */
  function parseLdJson(text) {
    // Letterboxd wraps its JSON in /* <![CDATA[ */ ... /* ]]> */ comments.
    const body = String(text || '')
      .replace(/^\s*\/\*\s*<!\[CDATA\[\s*\*\//, '')
      .replace(/\/\*\s*\]\]>\s*\*\/\s*$/, '');
    let data;
    try {
      data = JSON.parse(body);
    } catch {
      return [];
    }
    return [].concat(data)
      .flatMap((node) => (node && node['@graph'] ? [].concat(node['@graph']) : [node]))
      .filter((node) => node && typeof node === 'object');
  }

  function hasType(node, pattern) {
    return [].concat(node['@type'] || []).some((type) => pattern.test(type));
  }

  /** First plausible release year among values such as "2010-07-16", 2010 or "(2010)". */
  function pickYear(...values) {
    for (const value of values) {
      const match = /(?:^|\D)((?:18|19|20)\d{2})(?!\d)/.exec(String(value ?? ''));
      if (match) return Number(match[1]);
    }
    return undefined;
  }

  /** The film slug on a film's main page (including its in-page tabs), otherwise ''. */
  function filmSlug(path) {
    const match = /^\/film\/([^/]+)(?:\/(?:crew|details|genres|releases|studios))?\/?$/.exec(path || '');
    return match ? match[1] : '';
  }

  function sameFilm(url, slug) {
    const match = /\/film\/([^/?#]+)/.exec(url || '');
    return !match || match[1] === slug;
  }

  /**
   * @returns {{title: string, year?: number} | null} null means "no button".
   */
  function extractMovie({ slug, nodes = [], ogTitle = '', ogUrl = '', h1 = '', yearText = '' }) {
    const movie = nodes.find((node) => hasType(node, /^Movie$/) && sameFilm(node.url, slug));
    const social = sameFilm(ogUrl, slug) ? ogTitle : '';
    const title = cleanTitle(movie && movie.name) || cleanTitle(social) || cleanTitle(h1);
    if (!title) return null;
    const socialYear = /\(((?:18|19|20)\d{2})\)\s*$/.exec(social.trim());
    const released = movie ? [].concat(movie.releasedEvent || [])[0] : null;
    const year = pickYear(movie && movie.datePublished, released && released.startDate, socialYear && socialYear[1], yearText);
    return year ? { title, year } : { title };
  }

  function meta(property) {
    const node = document.querySelector(`meta[property="${property}"], meta[name="${property}"]`);
    return (node && node.getAttribute('content')) || '';
  }

  function ldNodes() {
    return [...document.querySelectorAll('script[type="application/ld+json"]')].flatMap((script) => parseLdJson(script.textContent));
  }

  // Current layout first, then the older film header.
  function findHeading() {
    return document.querySelector('.production-masthead h1, #featured-film-header h1, .film-header h1')
      || document.querySelector('h1.headline-1, h1.filmtitle');
  }

  function findAnchor() {
    const heading = findHeading();
    return heading ? heading.parentElement : null;
  }

  function readMovie() {
    const slug = filmSlug(location.pathname);
    if (!slug) return null;
    const heading = findHeading();
    let h1 = '';
    if (heading) {
      const copy = heading.cloneNode(true);
      copy.querySelectorAll('small').forEach((node) => node.remove());
      h1 = copy.textContent;
    }
    const anchor = findAnchor();
    const yearNode = anchor && anchor.querySelector('.releasedate a, .releaseyear a, small.number a, h1 small');
    return extractMovie({
      slug,
      nodes: ldNodes(),
      ogTitle: meta('og:title'),
      ogUrl: meta('og:url'),
      h1,
      yearText: yearNode ? yearNode.textContent : '',
    });
  }

  const ROOT_ATTR = 'data-cinedna-root';
  const SVG_NS = 'http://www.w3.org/2000/svg';
  const LABEL = 'Movies like this';
  const RELOAD_TEXT = 'Reload this page to use CineDNA';

  function svgNode(name, attributes) {
    const node = document.createElementNS(SVG_NS, name);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    return node;
  }

  function buildMark() {
    const svg = svgNode('svg', { class: 'cinedna-mark', viewBox: '0 0 24 24', width: '20', height: '20', 'aria-hidden': 'true', focusable: 'false' });
    svg.append(
      svgNode('rect', { x: '0.5', y: '0.5', width: '23', height: '23', rx: '6', fill: '#1b1530', stroke: '#ffc85c', 'stroke-opacity': '0.4' }),
      svgNode('path', { d: 'M8 4C8 9 16 9 16 12S8 15 8 20', fill: 'none', stroke: '#ffc85c', 'stroke-width': '1.8', 'stroke-linecap': 'round' }),
      svgNode('path', { d: 'M16 4C16 9 8 9 8 12S16 15 16 20', fill: 'none', stroke: '#ffc85c', 'stroke-width': '1.8', 'stroke-linecap': 'round' }),
      svgNode('path', { d: 'M9.5 6h5M9.5 18h5M10.5 9h3M10.5 15h3', fill: 'none', stroke: '#ffc85c', 'stroke-width': '1', 'stroke-linecap': 'round' }),
    );
    return svg;
  }

  function buildControl(info) {
    const root = document.createElement('div');
    root.className = `cinedna-root cinedna-${SITE}`;
    root.setAttribute(ROOT_ATTR, `${info.title}|${info.year || ''}`);

    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'cinedna-button';
    button.title = 'Find similar movies in CineDNA';
    const label = document.createElement('span');
    label.className = 'cinedna-label';
    label.textContent = LABEL;
    button.append(buildMark(), label);

    const status = document.createElement('span');
    status.className = 'cinedna-status';
    status.setAttribute('role', 'status');

    let busy = false;
    const finish = (error) => {
      busy = false;
      button.removeAttribute('aria-busy');
      label.textContent = LABEL;
      status.textContent = error || '';
    };

    button.addEventListener('click', (event) => {
      event.preventDefault();
      event.stopPropagation();
      if (busy || !event.isTrusted) return;
      busy = true;
      button.setAttribute('aria-busy', 'true');
      label.textContent = 'Opening CineDNA…';
      status.textContent = '';

      const message = { type: 'cinedna:similar', title: info.title };
      if (info.year) message.year = info.year;
      let reply;
      try {
        // Sent synchronously so the background still has the user gesture it
        // needs to open the side panel.
        reply = Promise.resolve(chrome.runtime.sendMessage(message));
      } catch (error) {
        reply = Promise.reject(error);
      }
      reply.then(
        (response) => {
          if (response && response.ok) finish();
          else finish(String((response && response.error) || 'CineDNA did not respond. Try again.').slice(0, 160));
        },
        () => finish(RELOAD_TEXT),
      );
    });

    root.append(button, status);
    return root;
  }

  /** Makes the page match what it should show: zero or one control, in place. */
  function sync() {
    const info = readMovie();
    const anchor = info && findAnchor();
    const existing = [...document.querySelectorAll(`[${ROOT_ATTR}]`)];
    const key = info && `${info.title}|${info.year || ''}`;
    if (anchor && existing.length === 1 && existing[0].parentElement === anchor && existing[0].getAttribute(ROOT_ATTR) === key) return;
    existing.forEach((node) => node.remove());
    if (anchor) anchor.append(buildControl(info));
  }

  function start() {
    let timer = 0;
    const schedule = () => {
      if (timer) return;
      timer = setTimeout(() => {
        timer = 0;
        sync();
      }, 200);
    };
    new MutationObserver(schedule).observe(document.documentElement, { childList: true, subtree: true, characterData: true });
    // Content scripts cannot see the page's history.pushState, so poll the URL.
    let href = location.href;
    setInterval(() => {
      if (location.href === href) return;
      href = location.href;
      schedule();
    }, 500);
    sync();
  }

  if (typeof document !== 'undefined' && typeof location !== 'undefined') start();

  if (typeof module !== 'undefined') module.exports = { decodeEntities, cleanTitle, parseLdJson, pickYear, filmSlug, extractMovie };
})();
