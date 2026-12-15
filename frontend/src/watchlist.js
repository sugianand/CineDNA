import { storedMovieList } from './storedMovies.js'
import { movieKey } from './taste.js'

const KEY = 'cinedna-watchlist-v1'
const MAX = 200

export function loadWatchlist() {
  try {
    return storedMovieList(JSON.parse(window.localStorage.getItem(KEY) || '[]'))
  } catch {
    return []
  }
}

export function isSaved(list, movie) {
  const key = movieKey(movie)
  return list.some((m) => movieKey(m) === key)
}

/** Add the movie if it isn't saved yet, otherwise remove it. */
export function toggleSaved(list, movie) {
  const key = movieKey(movie)
  const next = isSaved(list, movie)
    ? list.filter((m) => movieKey(m) !== key)
    : [movie, ...list].slice(0, MAX)
  try {
    window.localStorage.setItem(KEY, JSON.stringify(next))
  } catch {
    // The watchlist still works for this visit when storage is unavailable.
  }
  return next
}
