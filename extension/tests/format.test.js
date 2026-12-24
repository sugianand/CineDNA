import test from 'node:test'
import assert from 'node:assert/strict'
import {
  buildMovieUrl, buildSearchUrl, cleanQuery, initials, matchPercent, metaLine,
  normalizeApiBase, originPattern, posterThumb, selectionQuery, similarQuery,
} from '../lib/format.js'
import { parseMovieProfileLink } from '../../frontend/src/movieLinks.js'

const SITE = 'https://cinedna-hpji.onrender.com'

test('normalizeApiBase allows https and http://localhost only', () => {
  assert.equal(normalizeApiBase(' https://example.com/ '), 'https://example.com')
  assert.equal(normalizeApiBase('http://localhost:8000'), 'http://localhost:8000')
  for (const bad of ['', 'example.com', 'http://example.com', 'http://localhost.evil.com',
    'javascript:alert(1)', 'https://user:pw@example.com', 'https://example.com/?a=1']) {
    assert.equal(normalizeApiBase(bad), null, bad)
  }
  assert.equal(originPattern('http://localhost:8000'), 'http://localhost/*')
})

test('movie links are understood by the web app', () => {
  const tmdb = buildMovieUrl(SITE, { title: 'Am\u00e9lie & Co?', source: 'tmdb', source_id: '194', year: 2001 })
  assert.deepEqual(parseMovieProfileLink(new URL(tmdb).search),
    { title: 'Am\u00e9lie & Co?', source: 'tmdb', sourceId: '194', year: null })
  const local = buildMovieUrl(SITE, { title: 'Heat', source: 'cinedna', source_id: 'heat', year: 1995 })
  assert.deepEqual(parseMovieProfileLink(new URL(local).search),
    { title: 'Heat', source: 'cinedna', sourceId: null, year: 1995 })
})

test('search link carries the query in vibe mode', () => {
  const url = new URL(buildSearchUrl(SITE, 'slow & sad #1'))
  assert.equal(url.searchParams.get('q'), 'slow & sad #1')
  assert.equal(url.searchParams.get('mode'), 'vibe')
})

test('posterThumb shrinks TMDB posters and rejects other hosts', () => {
  assert.equal(posterThumb('https://image.tmdb.org/t/p/w500/a.jpg'), 'https://image.tmdb.org/t/p/w154/a.jpg')
  for (const bad of [null, '', '/t/p/w500/a.jpg', 'http://image.tmdb.org/t/p/w500/a.jpg',
    'https://image.tmdb.org.evil.com/a.jpg', 'javascript:alert(1)']) {
    assert.equal(posterThumb(bad), null, String(bad))
  }
})

test('queries from pages are trimmed and capped', () => {
  assert.equal(selectionQuery('  Blade\n Runner '), 'movies like Blade Runner')
  assert.equal(selectionQuery('   '), null)
  assert.equal(selectionQuery(undefined), null)
  assert.equal(selectionQuery('x'.repeat(900)).length, 'movies like '.length + 200)
  assert.ok(selectionQuery('\u{1F3AC}'.repeat(300)).isWellFormed())
  assert.equal(similarQuery('Arrival', 2016), 'movies like Arrival (2016)')
  assert.equal(similarQuery('Arrival'), 'movies like Arrival')
  assert.equal(similarQuery('Arrival', '2016'), 'movies like Arrival')
  assert.equal(similarQuery(42), null)
  assert.equal(similarQuery(' '), null)
  assert.equal(cleanQuery('a'.repeat(600)).length, 500)
})

test('display helpers', () => {
  assert.equal(matchPercent(87.4), 87)
  assert.equal(matchPercent(140), 100)
  assert.equal(matchPercent(undefined), null)
  assert.equal(metaLine({ year: 1999, genres: ['A', 'B', 'C', 'D'] }), '1999 \u00b7 A, B, C')
  assert.equal(metaLine({ year: null, genres: [] }), '')
  assert.equal(initials('the grand budapest hotel'), 'TG')
  assert.equal(initials(''), 'CD')
})
