import { useEffect, useState } from 'react'
import { fetchSimilar, getCachedSimilar, getSimilarKey } from '../similarMovies.js'

/** Suggestions for the open movie: null while loading, [] when there are none. */
export function useSimilarMovies(api, movie) {
  const key = getSimilarKey(movie)
  const [loaded, setLoaded] = useState({ key: null, movies: null })

  useEffect(() => {
    if (getCachedSimilar(movie)) return undefined
    const controller = new AbortController()
    fetchSimilar(api, movie, { signal: controller.signal })
      .then((movies) => setLoaded({ key, movies }))
      // Suggestions are an extra: on failure the section just goes away.
      .catch(() => { if (!controller.signal.aborted) setLoaded({ key, movies: [] }) })
    return () => controller.abort()
  }, [api, key])

  return getCachedSimilar(movie) ?? (loaded.key === key ? loaded.movies : null)
}
