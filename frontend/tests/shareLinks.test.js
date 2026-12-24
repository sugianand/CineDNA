import assert from 'node:assert/strict'
import test from 'node:test'
import { parseMovieProfileLink } from '../src/movieLinks.js'
import { parseSearchLink } from '../src/searchLinks.js'
import { getMovieShareUrl, getSearchShareUrl, shareLink } from '../src/shareLinks.js'

const HERE = 'https://example.test/?q=heist&mode=vibe&utm=x#top'

test('a movie share link names only the movie', () => {
  assert.equal(
    getMovieShareUrl(HERE, { title: 'Coco', year: 2017 }),
    'https://example.test/?movie=Coco&year=2017',
  )
  const url = new URL(getMovieShareUrl(HERE, { title: 'Up & Away?', source: 'tmdb', source_id: '14160' }))
  assert.deepEqual(parseMovieProfileLink(url.search), {
    title: 'Up & Away?', source: 'tmdb', sourceId: '14160', year: null,
  })
})

test('a search share link names only the search', () => {
  const url = new URL(getSearchShareUrl(
    'https://example.test/?movie=Coco&utm=x#top',
    { query: 'slow & "rainy"', mode: 'title' },
  ))
  assert.equal(url.origin + url.pathname + url.hash, 'https://example.test/')
  assert.deepEqual([...url.searchParams.keys()], ['q', 'mode'])
  assert.deepEqual(parseSearchLink(url.search), { query: 'slow & "rainy"', mode: 'title' })
})

const link = { title: 'Coco', url: 'https://example.test/?movie=Coco' }

function fakeBrowser({ share, writeText = async () => {} } = {}) {
  const copied = []
  return {
    copied,
    share,
    clipboard: { writeText: async (text) => { await writeText(text); copied.push(text) } },
  }
}

const failWith = (name) => async () => { throw Object.assign(new Error(name), { name }) }

test('the share sheet is used when there is one', async () => {
  const shared = []
  const browser = fakeBrowser({ share: async (data) => shared.push(data) })
  assert.equal(await shareLink(link, browser), 'shared')
  assert.deepEqual(shared, [link])
  assert.deepEqual(browser.copied, [])
})

test('without a share sheet the link is copied', async () => {
  const browser = fakeBrowser()
  assert.equal(await shareLink(link, browser), 'copied')
  assert.deepEqual(browser.copied, [link.url])
})

test('closing the share sheet does not copy', async () => {
  const browser = fakeBrowser({ share: failWith('AbortError') })
  assert.equal(await shareLink(link, browser), 'cancelled')
  assert.deepEqual(browser.copied, [])
})

test('a share sheet that fails falls back to copying', async () => {
  const browser = fakeBrowser({ share: failWith('NotAllowedError') })
  assert.equal(await shareLink(link, browser), 'copied')
})

test('a refused clipboard is reported', async () => {
  assert.equal(await shareLink(link, fakeBrowser({ writeText: failWith('NotAllowedError') })), 'failed')
  assert.equal(await shareLink(link, {}), 'failed')
})
