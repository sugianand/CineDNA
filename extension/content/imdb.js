// CineDNA: adds a "Movies like this" button to IMDb movie pages.
(() => {
  'use strict';

  const SITE = 'imdb';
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
      .replace(/\s*[-–|]\s*IMDb\s*$/i, '')
      .replace(/\s*⭐.*$/, '')
      .replace(/\s*\((?:(?:TV Movie|TV Short|TV Special|Video|Short)\s+)?(?:18|19|20)\d{2}\)\s*$/i, '')
      .trim()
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

  /** The tt id when the path is a title's main page, otherwise ''. */
  function titleId(path) {
    const match = /^\/title\/(tt\d+)\/?$/.exec(path || '');
    return match ? match[1] : '';
  }

  /** False only when a URL clearly names a different title (stale after client navigation). */
  function sameTitle(url, id) {
    const match = /\/title\/(tt\d+)/.exec(url || '');
    return !match || match[1] === id;
  }

  const SKIP_TYPES = /^(TVSeries|TVEpisode|TVSeason|TVMiniSeries|CreativeWorkSeries|CreativeWorkSeason|Episode|VideoGame|PodcastSeries|PodcastEpisode|MusicVideoObject)$/;
  const MOVIE_TYPES = /^(Movie|TVMovie|ShortFilm)$/;
  const SKIP_HERO_TEXT = /TV (Mini[ -])?Series|TV Episode|Episode aired|Video Game|Podcast (Series|Episode)|Music Video/;

  /**
   * Decides what, if anything, this page is about.
   * @returns {{title: string, year?: number} | null} null means "no button".
   */
  function extractMovie({ id, nodes = [], ogTitle = '', ogType = '', ogUrl = '', h1 = '', heroText = '', yearText = '' }) {
    const current = nodes.filter((node) => sameTitle(node.url, id));
    if (current.some((node) => hasType(node, SKIP_TYPES))) return null;
    const movie = current.find((node) => hasType(node, MOVIE_TYPES));
    const metaIsCurrent = sameTitle(ogUrl, id);
    if (!movie && ((metaIsCurrent && /tv_show|episode/.test(ogType)) || SKIP_HERO_TEXT.test(heroText))) return null;

    const social = metaIsCurrent ? ogTitle : '';
    if (/\((?:TV (?:Mini[ -])?Series|TV Episode|Video Game|Podcast)/i.test(social)) return null;
    const socialYear = /\((?:[A-Za-z ]+ )?((?:18|19|20)\d{2})\)/.exec(social);
    // IMDb puts the original-language title in `name` and the displayed one in
    // `alternateName`; the displayed one searches better.
    const title = cleanTitle(movie && (movie.alternateName || movie.name))
      || cleanTitle(/^IMDb\b/i.test(social) ? '' : social)
      || cleanTitle(h1);
    if (!title) return null;
    const year = pickYear(movie && movie.datePublished, socialYear && socialYear[1], yearText);
    return year ? { title, year } : { title };
  }

  function meta(property) {
    const node = document.querySelector(`meta[property="${property}"], meta[name="${property}"]`);
    return (node && node.getAttribute('content')) || '';
  }

  function ldNodes() {
    return [...document.querySelectorAll('script[type="application/ld+json"]')].flatMap((script) => parseLdJson(script.textContent));
  }

  function findHeading() {
    return document.querySelector('[data-testid="hero__primary-text"]') || document.querySelector('h1[data-testid="hero__pageTitle"]');
  }

  /** The hero column that holds the title, original title and metadata list. */
  function findAnchor() {
    const heading = findHeading();
    if (!heading) return null;
    return (heading.closest('h1') || heading).parentElement;
  }

  function readMovie() {
    const id = titleId(location.pathname);
    if (!id) return null;
    const heading = findHeading();
    const anchor = findAnchor();
    const facts = anchor ? [...anchor.querySelectorAll(':scope > ul')] : [];
    const yearLink = facts.map((list) => list.querySelector('a[href*="releaseinfo"]')).find(Boolean);
    return extractMovie({
      id,
      nodes: ldNodes(),
      ogTitle: meta('og:title'),
      ogType: meta('og:type'),
      ogUrl: meta('og:url'),
      h1: heading ? heading.textContent : '',
      heroText: facts.map((list) => list.textContent).join(' '),
      yearText: yearLink ? yearLink.textContent : '',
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

  if (typeof module !== 'undefined') module.exports = { decodeEntities, cleanTitle, parseLdJson, pickYear, titleId, extractMovie };
})();
