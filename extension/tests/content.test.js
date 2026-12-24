import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = (name) => readFileSync(new URL(`../content/${name}`, import.meta.url), 'utf8');

// The content scripts are classic scripts, so evaluate them with a stand-in
// `module`. There is no `document` here, so nothing touches a page.
function load(name) {
  const module = { exports: {} };
  new Function('module', source(name))(module);
  return module.exports;
}

const imdb = load('imdb.js');
const letterboxd = load('letterboxd.js');
const id = 'tt1375666';
const movie = { '@type': 'Movie', url: `https://www.imdb.com/title/${id}/`, name: 'Inception', datePublished: '2010-07-16' };

for (const name of ['imdb.js', 'letterboxd.js']) {
  test(`${name} is harmless with no module and no document`, () => {
    const context = vm.createContext({});
    vm.runInContext(source(name), context);
    assert.deepEqual(Object.keys(context), []);
  });

  test(`${name} makes no network requests and uses no innerHTML`, () => {
    assert.doesNotMatch(source(name), /\bfetch\(|XMLHttpRequest|WebSocket|sendBeacon|innerHTML|insertAdjacentHTML|\beval\(/);
  });
}

test('parseLdJson handles CDATA wrappers, @graph and bad input', () => {
  const wrapped = '\n/* <![CDATA[ */\n{"@type":"Movie","name":"Heat"}\n/* ]]> */\n';
  assert.equal(letterboxd.parseLdJson(wrapped)[0].name, 'Heat');
  assert.equal(imdb.parseLdJson('{"@graph":[{"@type":"Movie"}]}')[0]['@type'], 'Movie');
  assert.deepEqual(imdb.parseLdJson('{nope'), []);
  assert.deepEqual(imdb.parseLdJson('null'), []);
});

test('titles are decoded and cleaned', () => {
  assert.equal(imdb.cleanTitle('Inception (2010) - IMDb'), 'Inception');
  assert.equal(imdb.cleanTitle('Inception (2010) ⭐ 8.8 | Action, Sci-Fi'), 'Inception');
  assert.equal(imdb.cleanTitle('Schindler&apos;s List'), "Schindler's List");
  assert.equal(imdb.cleanTitle('Fast &amp; Furious &#x26; &#38;'), 'Fast & Furious & &');
  assert.equal(imdb.cleanTitle('(500) Days of Summer'), '(500) Days of Summer');
  assert.equal(letterboxd.cleanTitle('\u200eDune: Part\u00a0Two (2024) • Letterboxd'), 'Dune: Part Two');
});

test('pickYear takes the first plausible year', () => {
  assert.equal(imdb.pickYear(undefined, '2010-07-16'), 2010);
  assert.equal(imdb.pickYear('', 'n/a', 1999), 1999);
  assert.equal(imdb.pickYear('12345', '1500'), undefined);
});

test('only main title and film pages qualify', () => {
  assert.equal(imdb.titleId('/title/tt1375666/'), id);
  assert.equal(imdb.titleId('/title/tt1375666/fullcredits/'), '');
  assert.equal(letterboxd.filmSlug('/film/inception/'), 'inception');
  assert.equal(letterboxd.filmSlug('/film/inception/crew/'), 'inception');
  assert.equal(letterboxd.filmSlug('/film/inception/reviews/'), '');
});

test('IMDb prefers ld+json and the displayed title', () => {
  assert.deepEqual(imdb.extractMovie({ id, nodes: [movie], h1: 'Other' }), { title: 'Inception', year: 2010 });
  const foreign = { '@type': 'Movie', name: 'Sen to Chihiro no kamikakushi', alternateName: 'Spirited Away', datePublished: '2001-07-20' };
  assert.deepEqual(imdb.extractMovie({ id, nodes: [foreign] }), { title: 'Spirited Away', year: 2001 });
});

test('IMDb falls back to og:title, then the h1', () => {
  assert.deepEqual(imdb.extractMovie({ id, ogTitle: 'Heat (1995) ⭐ 8.3 | Crime' }), { title: 'Heat', year: 1995 });
  assert.deepEqual(imdb.extractMovie({ id, h1: 'Heat', yearText: '1995' }), { title: 'Heat', year: 1995 });
  assert.deepEqual(imdb.extractMovie({ id, h1: 'Heat' }), { title: 'Heat' });
  assert.equal(imdb.extractMovie({ id }), null);
});

test('IMDb skips series, episodes and games', () => {
  for (const type of ['TVSeries', 'TVEpisode', 'VideoGame']) {
    assert.equal(imdb.extractMovie({ id, nodes: [{ '@type': type, name: 'X' }], h1: 'X' }), null);
  }
  assert.equal(imdb.extractMovie({ id, h1: 'X', ogType: 'video.tv_show' }), null);
  assert.equal(imdb.extractMovie({ id, h1: 'X', heroText: 'TV Series2008–2013' }), null);
  assert.equal(imdb.extractMovie({ id, h1: 'X', ogTitle: 'X (TV Series 2008–2013)' }), null);
});

test('IMDb ignores stale metadata left over from the previous page', () => {
  const stale = { ...movie, url: 'https://www.imdb.com/title/tt0000001/' };
  const result = imdb.extractMovie({ id, nodes: [stale], ogTitle: 'Old (1990)', ogUrl: stale.url, h1: 'New', yearText: '2020' });
  assert.deepEqual(result, { title: 'New', year: 2020 });
});

test('Letterboxd reads releasedEvent and ignores dateCreated', () => {
  const node = { '@type': 'Movie', name: 'Inception', dateCreated: '2011-05-01', releasedEvent: [{ startDate: '2010' }] };
  assert.deepEqual(letterboxd.extractMovie({ slug: 'inception', nodes: [node] }), { title: 'Inception', year: 2010 });
  assert.deepEqual(letterboxd.extractMovie({ slug: 'inception', ogTitle: 'Inception (2010)' }), { title: 'Inception', year: 2010 });
  assert.deepEqual(letterboxd.extractMovie({ slug: 'heat-1995', h1: ' Heat ', yearText: '1995' }), { title: 'Heat', year: 1995 });
});
