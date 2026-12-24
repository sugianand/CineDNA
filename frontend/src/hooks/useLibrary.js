import { useState } from 'react'
import { clearTaste, loadTaste, rateMovie } from '../taste.js'
import { loadWatchlist, toggleSaved } from '../watchlist.js'

/** The watchlist and thumbs ratings kept on this device. */
export function useLibrary() {
  const [taste, setTaste] = useState(loadTaste)
  const [watchlist, setWatchlist] = useState(loadWatchlist)

  function toggleWatchlist(movie) {
    setWatchlist((current) => toggleSaved(current, movie))
  }

  function rate(movie, rating) {
    setTaste((current) => rateMovie(current, movie, rating))
  }

  function resetTaste() {
    setTaste(clearTaste())
  }

  return { watchlist, setWatchlist, taste, setTaste, toggleWatchlist, rate, resetTaste }
}
