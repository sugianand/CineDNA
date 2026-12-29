import test from 'node:test'
import assert from 'node:assert/strict'
import { fetchDetails, fetchProviders } from '../lib/api.js'
import { createCache } from '../lib/cache.js'
import {
  buildInfoUrl, groupProviders, parseDetails, parseProviders, runtimeLabel, safeLogoUrl, safeProviderUrl, safeWatchLink, trailerUrl,
} from '../lib/details.js'

const logo = 'https://image.tmdb.org/t/p/w92/a.jpg'

test('details URLs carry the title, a valid year and only TMDB ids', () => {
  assert.equal(
    buildInfoUrl('https://x.test', 'details', { title: 'Heat & Dust', year: 1983, source: 'tmdb', source_id: '42' }),
    'https://x.test/api/details?title=Heat+%26+Dust&year=1983&source_id=42',
  )
  assert.equal(
    buildInfoUrl('https://x.test', 'providers', { title: 'A', year: 0, source: 'curated', source_id: '42' }),
    'https://x.test/api/providers?title=A',
  )
  assert.equal(
    buildInfoUrl('https://x.test', 'providers', { title: 'A', source: 'tmdb', source_id: 'x1' }),
    'https://x.test/api/providers?title=A',
  )
})

test('providers are grouped in order, deduplicated, with TMDB logos only', () => {
  const groups = groupProviders([
    { name: 'Apple TV', kind: 'buy', logo_url: logo },
    { name: 'Apple TV', kind: 'rent', logo_url: 'https://evil.example/a.jpg' },
    { name: 'Netflix', kind: 'stream', logo_url: logo },
    { name: 'Netflix', kind: 'stream', logo_url: logo },
    { name: ' ', kind: 'stream' },
    { name: 'Odd', kind: 'other' },
    null,
  ])
  assert.deepEqual(groups.map((group) => [group.label, group.providers.map((p) => p.name)]), [
    ['Stream', ['Netflix']], ['Rent', ['Apple TV']], ['Buy', ['Apple TV']],
  ])
  assert.equal(groups[0].providers[0].logo, logo)
  assert.equal(groups[1].providers[0].logo, null)
  assert.deepEqual(groupProviders(undefined), [])
})

test('only safe logo and watch links pass', () => {
  assert.equal(safeLogoUrl(logo), logo)
  for (const bad of ['http://image.tmdb.org/a.jpg', 'https://image.tmdb.org.evil.example/a.jpg', 'data:image/png,x', null]) {
    assert.equal(safeLogoUrl(bad), null)
  }
  assert.ok(safeWatchLink('https://www.themoviedb.org/movie/1/watch?locale=US'))
  assert.ok(safeWatchLink('https://www.justwatch.com/us/movie/heat'))
  for (const bad of ['javascript:alert(1)', 'https://evil.example/', 'https://u@www.justwatch.com/', undefined]) {
    assert.equal(safeWatchLink(bad), null)
  }
})

test('providers keep a direct link only when it is a sound https URL', () => {
  const direct = 'https://www.primevideo.com/search?phrase=Heat'
  assert.equal(safeProviderUrl(direct), direct)
  for (const bad of ['http://www.netflix.com/', 'javascript:alert(1)', 'https://u:p@aha.video/', '/search', null]) {
    assert.equal(safeProviderUrl(bad), null)
  }
  const [group] = groupProviders([
    { name: 'Prime', kind: 'stream', url: direct },
    { name: 'Other', kind: 'stream', url: null },
  ])
  assert.deepEqual(group.providers.map((provider) => provider.url), [direct, null])
})

test('trailer keys are validated', () => {
  assert.equal(trailerUrl('dQw4w9WgXcQ'), 'https://www.youtube.com/watch?v=dQw4w9WgXcQ')
  for (const bad of ['short', 'a'.repeat(21), 'abc def123', 'abc&list=1', '', null, 1234567]) {
    assert.equal(trailerUrl(bad), null)
  }
})

test('details are reduced to what the panel shows', () => {
  const parsed = parseDetails({
    found: true, runtime: 116, rating: 7.6, certification: 'PG-13', directors: ['D'],
    cast: [1, 2, 3, 4].map((n) => ({ name: `N${n}`, character: n === 1 ? 'C' : '' })),
    trailer_youtube_key: 'bad key', overview: ' O ',
  })
  assert.equal(parsed.facts, '1h 56m · ★ 7.6/10 · PG-13')
  assert.deepEqual(parsed.cast.map((p) => p.name), ['N1', 'N2', 'N3'])
  assert.equal(parsed.trailer, null)
  assert.equal(parsed.overview, 'O')
  assert.equal(parseDetails({ available: true, found: false }).found, false)
  assert.equal(parseDetails({ nope: 1 }), null)
  assert.equal(parseProviders({}), null)
  assert.equal(runtimeLabel(120), '2h')
  assert.equal(runtimeLabel(45), '45m')
  assert.equal(runtimeLabel(null), '')
})

test('providers and details are fetched and checked', async (t) => {
  const urls = []
  t.mock.method(globalThis, 'fetch', async (url) => {
    urls.push(url)
    return new Response(JSON.stringify(url.includes('providers')
      ? { region: 'US', link: null, providers: [], available: true }
      : { unexpected: true }))
  })
  assert.deepEqual(await fetchProviders('https://x.test', { title: 'A' }), { available: true, link: null, groups: [] })
  await assert.rejects(fetchDetails('https://x.test', { title: 'A' }), /unexpected answer/)
  assert.deepEqual(urls, ['https://x.test/api/providers?title=A', 'https://x.test/api/details?title=A'])
})

test('the cache shares requests, persists answers and forgets failures', async () => {
  const data = {}
  const storage = { get: async (key) => ({ [key]: data[key] }), set: async (items) => Object.assign(data, items) }
  let calls = 0
  const load = async () => ({ n: ++calls })
  const cached = createCache(storage)
  const [a, b] = await Promise.all([cached('k', load), cached('k', load)])
  assert.equal(a, b)
  assert.deepEqual(await createCache(storage)('k', load), { n: 1 })

  await assert.rejects(cached('f', async () => { throw new Error('down') }), /down/)
  assert.deepEqual(await cached('f', load), { n: 2 })

  await cached('u', async () => ({ available: false }))
  assert.deepEqual(await cached('u', load), { n: 3 })
})

test('a missing details response does not hide a later successful lookup', async () => {
  const data = { 'cache:old': { found: false } }
  const storage = { get: async (key) => ({ [key]: data[key] }), set: async (items) => Object.assign(data, items) }
  const cached = createCache(storage)
  const recovered = { found: true, facts: '1h 40m' }

  assert.deepEqual(await cached('new', async () => ({ found: false })), { found: false })
  assert.equal(data['cache:new'], undefined)
  assert.deepEqual(await cached('new', async () => recovered), recovered)
  assert.deepEqual(await cached('old', async () => recovered), recovered)
})
