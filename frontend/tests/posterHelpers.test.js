import test from 'node:test'
import assert from 'node:assert/strict'
import { getPosterInitials, withFallbackPoster } from '../src/posterHelpers.js'

test('initials come from the first two words', () => {
  assert.equal(getPosterInitials('  the   dark knight '), 'TD')
  assert.equal(getPosterInitials('Dune'), 'D')
  assert.equal(getPosterInitials('   '), 'CD')
})

test('the details poster is only borrowed when the movie has none', () => {
  const bare = { title: 'Dune' }
  const own = { title: 'Dune', poster_url: 'own.jpg' }
  assert.equal(withFallbackPoster(own, { poster_url: 'other.jpg' }), own)
  assert.equal(withFallbackPoster(bare, null), bare)
  assert.equal(withFallbackPoster(bare, { poster_url: 'other.jpg' }).poster_url, 'other.jpg')
})
