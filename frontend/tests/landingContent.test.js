import assert from 'node:assert/strict'
import test from 'node:test'
import { EXAMPLE_SEARCHES, getExampleHref } from '../src/landingContent.js'
import { parseSearchLink } from '../src/searchLinks.js'

test('every example search is read back by the app as a vibe search', () => {
  for (const query of EXAMPLE_SEARCHES) {
    const href = getExampleHref('https://cinedna.example/', query)
    const { search } = new URL(href, 'https://cinedna.example')
    assert.deepEqual(parseSearchLink(search), { query, mode: 'vibe' })
  }
})

test('an example search drops any open movie and hash', () => {
  assert.equal(
    getExampleHref('https://cinedna.example/?movie=Up&year=2009#how', 'heist movie'),
    '/?q=heist+movie&mode=vibe',
  )
})
