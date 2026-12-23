import { storedMovieList } from './storedMovies.js'

const KEY = 'cinedna-taste-v1'
const MAX = 60

export function movieKey(movie) {
  return `${movie.source || 'cinedna'}:${movie.source_id || movie.title}:${movie.year || 0}`
}

export function loadTaste() {
  try {
    const raw = JSON.parse(window.localStorage.getItem(KEY) || '{}')
    return { liked: storedMovieList(raw.liked), disliked: storedMovieList(raw.disliked) }
  } catch {
    return { liked: [], disliked: [] }
  }
}

function save(taste) {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(taste))
  } catch {
    // Ratings still work for this visit when storage is unavailable.
  }
}

/** Replace all ratings, e.g. with ones synced from the server. */
export function storeTaste(taste) {
  const next = {
    liked: storedMovieList(taste?.liked).slice(0, MAX),
    disliked: storedMovieList(taste?.disliked).slice(0, MAX),
  }
  save(next)
  return next
}

/** Toggle a rating: 'up', 'down', or the same value again to clear it. */
export function rateMovie(taste, movie, rating) {
  const key = movieKey(movie)
  const liked = taste.liked.filter((m) => movieKey(m) !== key)
  const disliked = taste.disliked.filter((m) => movieKey(m) !== key)
  const current = ratingFor(taste, movie)
  if (current !== rating) {
    if (rating === 'up') liked.unshift(movie)
    if (rating === 'down') disliked.unshift(movie)
  }
  const next = { liked: liked.slice(0, MAX), disliked: disliked.slice(0, MAX) }
  save(next)
  return next
}

export function ratingFor(taste, movie) {
  const key = movieKey(movie)
  if (taste.liked.some((m) => movieKey(m) === key)) return 'up'
  if (taste.disliked.some((m) => movieKey(m) === key)) return 'down'
  return null
}

export function clearTaste() {
  save({ liked: [], disliked: [] })
  return { liked: [], disliked: [] }
}
