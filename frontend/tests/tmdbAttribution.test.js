import assert from 'node:assert/strict'
import test from 'node:test'

import {
  TMDB_ATTRIBUTION_NOTICE,
  TMDB_HOME_URL,
  TMDB_LOGO_URL,
} from '../src/tmdbAttribution.js'

test('TMDB credits use the approved host, logo asset, and required notice', () => {
  const home = new URL(TMDB_HOME_URL)
  const logo = new URL(TMDB_LOGO_URL)

  assert.equal(home.origin, 'https://www.themoviedb.org')
  assert.equal(logo.origin, home.origin)
  assert.match(logo.pathname, /^\/assets\/2\/v4\/logos\/v2\/blue_long_2-[a-f0-9]+\.svg$/)
  assert.equal(
    TMDB_ATTRIBUTION_NOTICE,
    'This product uses the TMDB API but is not endorsed or certified by TMDB.',
  )
})
