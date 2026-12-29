import assert from 'node:assert/strict'
import test from 'node:test'

import { parseWatchProviderResponse } from '../src/watchProviders.js'

test('provider responses reject malformed top-level shapes', () => {
  assert.equal(parseWatchProviderResponse(null), null)
  assert.equal(parseWatchProviderResponse([]), null)
  assert.equal(parseWatchProviderResponse({ providers: null }), null)
})

test('unavailable provider responses do not need a provider collection', () => {
  assert.deepEqual(
    parseWatchProviderResponse({ available: false }),
    { available: false, link: null, providers: [] },
  )
})

test('provider responses keep safe unique display entries and official links', () => {
  assert.deepEqual(
    parseWatchProviderResponse({
      available: true,
      link: ' https://www.themoviedb.org/movie/42/watch?locale=US ',
      providers: [
        { name: ' Max ', kind: 'stream', logo_url: 'https://image.tmdb.org/t/p/w92/max.png' },
        { name: 'max', kind: 'rent', logo_url: 'https://image.tmdb.org/t/p/w92/duplicate.png' },
        { name: 'Store', kind: 'unknown', logo_url: null },
        null,
      ],
    }),
    {
      available: true,
      link: 'https://www.themoviedb.org/movie/42/watch?locale=US',
      providers: [
        { name: 'Max', kind: 'stream', logo_url: 'https://image.tmdb.org/t/p/w92/max.png', url: null },
      ],
    },
  )
})

test('provider responses discard untrusted outbound and image URLs', () => {
  assert.deepEqual(
    parseWatchProviderResponse({
      link: 'https://example.com/watch',
      providers: [{ name: 'Store', kind: 'buy', logo_url: 'https://example.com/logo.png' }],
    }),
    {
      available: true,
      link: null,
      providers: [{ name: 'Store', kind: 'buy', logo_url: null, url: null }],
    },
  )
})

test('each provider keeps its direct link only when it is a sound https URL', () => {
  const urls = [
    'https://www.netflix.com/search?q=Heat', 'http://www.netflix.com/search?q=Heat',
    'javascript:alert(1)', 'https://user@aha.video/', '/search?q=Heat', 42, undefined,
  ]
  const { providers } = parseWatchProviderResponse({
    providers: urls.map((url, id) => ({ name: `P${id}`, kind: 'stream', url })),
  })
  assert.deepEqual(providers.map((provider) => provider.url), [urls[0], null, null, null, null, null, null])
})
