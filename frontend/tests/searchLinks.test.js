import assert from 'node:assert/strict'
import test from 'node:test'
import { getAppHomeHref } from '../src/movieLinks.js'
import { getSearchExitHref, getSearchHref, parseSearchLink } from '../src/searchLinks.js'

test('a search link reads its query and mode', () => {
  assert.deepEqual(parseSearchLink('?q=funny%20heist%20movie&mode=vibe'), {
    query: 'funny heist movie', mode: 'vibe',
  })
  assert.deepEqual(parseSearchLink('?q=Up&mode=title'), { query: 'Up', mode: 'title' })
})

test('a missing or unknown mode means a vibe search', () => {
  assert.equal(parseSearchLink('?q=slow+burn').mode, 'vibe')
  assert.equal(parseSearchLink('?q=slow+burn&mode=nope').mode, 'vibe')
})

test('queries are tidied the same way as typed ones', () => {
  assert.equal(parseSearchLink('?q=%20%20slow%20%20%20burn%20').query, 'slow burn')
})

test('queries the search box would refuse are ignored', () => {
  for (const search of ['', '?mode=vibe', '?q=', '?q=%20%20', '?q=ab', `?q=${'a'.repeat(501)}`]) {
    assert.equal(parseSearchLink(search), null, search)
  }
  assert.ok(parseSearchLink(`?q=${'a'.repeat(500)}`))
})

test('built links round-trip and leave the open movie behind', () => {
  const query = 'மணி ரத்னம் & friends? #1'
  const href = getSearchHref(
    'https://example.test/?utm=x&movie=Heat&source=tmdb&source_id=9&year=1995#top',
    { query, mode: 'vibe' },
  )
  const params = new URLSearchParams(href.slice(1))
  assert.deepEqual([...params.keys()].sort(), ['mode', 'q', 'utm'])
  assert.deepEqual(parseSearchLink(href.slice(1)), { query, mode: 'vibe' })
})

test('leaving results keeps unrelated parameters and the hash', () => {
  assert.equal(getSearchExitHref('https://example.test/?q=a&mode=title&utm=x#access_token=1'), '/?utm=x#access_token=1')
  assert.equal(getSearchExitHref('https://example.test/?q=a&mode=vibe'), '/')
})

test('the home link drops the search', () => {
  assert.equal(getAppHomeHref('https://example.test/?q=heist&mode=vibe'), '/')
})
