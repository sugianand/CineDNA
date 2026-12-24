import { useState } from 'react'
import { loadRecentSearches, storeRecentSearches, updateRecentSearches } from '../searchHistory.js'

export function useRecentSearches() {
  const [recentSearches, setRecentSearches] = useState(loadRecentSearches)

  function rememberSearch(query, mode, referenceMovie = null) {
    setRecentSearches((current) => {
      const next = updateRecentSearches(current, query, mode, referenceMovie)
      storeRecentSearches(next)
      return next
    })
  }

  return { recentSearches, rememberSearch }
}
