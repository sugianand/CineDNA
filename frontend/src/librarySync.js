import { storedMovieList } from './storedMovies.js'
import { movieKey } from './taste.js'

const LIMITS = { watchlist: 200, liked: 60, disliked: 60 }

export function emptyLibrary() {
  return { watchlist: [], liked: [], disliked: [] }
}

/** Sanitize and cap an untrusted server row. */
export function libraryFromRow(row) {
  const library = emptyLibrary()
  for (const [name, max] of Object.entries(LIMITS)) {
    library[name] = storedMovieList(row?.[name]).slice(0, max)
  }
  return library
}

export function libraryToRow(library) {
  return libraryFromRow(library)
}

// Keeps the first movie seen for each key; adds the keys it keeps to `seen`.
function unseen(movies, seen) {
  return movies.filter((movie) => {
    const key = movieKey(movie)
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
}

/** Union of both libraries, local entries first. This device's ratings win. */
export function mergeLibraries(local, remote) {
  const mine = libraryFromRow(local)
  const theirs = libraryFromRow(remote)
  const saved = new Set()
  // One set across both rating lists, so a movie gets only one rating.
  // Both local lists go first, so they claim their keys before any remote rating.
  const rated = new Set()
  const liked = unseen(mine.liked, rated)
  const disliked = unseen(mine.disliked, rated)
  liked.push(...unseen(theirs.liked, rated))
  disliked.push(...unseen(theirs.disliked, rated))

  return libraryFromRow({
    watchlist: unseen([...mine.watchlist, ...theirs.watchlist], saved),
    liked,
    disliked,
  })
}

/** True when all three lists hold the same movies in the same order. */
export function librariesEqual(a, b) {
  return Object.keys(LIMITS).every((name) => {
    const left = a?.[name] ?? []
    const right = b?.[name] ?? []
    return left.length === right.length
      && left.every((movie, i) => movieKey(movie) === movieKey(right[i]))
  })
}
