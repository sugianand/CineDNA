import { useEffect, useMemo, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { API } from '../api.js'
import { createRequestTracker } from '../requestTracker.js'
import {
  INITIAL_VIBE_RESULTS,
  MAX_VIBE_RESULTS,
  TITLE_RESULT_LIMIT,
  WATCHLIST_RESPONSE,
  withSavedMovies,
} from '../resultsView.js'
import {
  DEFAULT_VIBE_QUERY,
  getApiSearchMode,
  getExampleSearches,
  getResponseMode,
  getSearchModeFromTabKey,
  validateSearchQuery,
} from '../searchRouting.js'
import { needsScrollToResults } from '../viewNavigation.js'
import { useRecentSearches } from './useRecentSearches.js'

/**
 * Everything behind the search box and the results below it: the query, the
 * active tab, the request in flight and whatever it returned. The watchlist is
 * shown through the same results area, so it lives here too.
 */
export function useSearch({ watchlist, expandedCatalog }) {
  const [query, setQuery] = useState(DEFAULT_VIBE_QUERY)
  const [mode, setMode] = useState('vibe')
  const [loading, setLoading] = useState(false)
  const [storedResponse, setResponse] = useState(null)
  const [responseMode, setResponseMode] = useState('vibe')
  const [visibleVibeResults, setVisibleVibeResults] = useState(INITIAL_VIBE_RESULTS)
  const [error, setError] = useState('')
  const { recentSearches, rememberSearch } = useRecentSearches()
  const searchRequests = useRef(null)
  const searchInput = useRef(null)
  const resultsSection = useRef(null)
  const resultsHeading = useRef(null)
  const errorMessage = useRef(null)
  const modeButtons = useRef({})

  if (searchRequests.current === null) {
    searchRequests.current = createRequestTracker()
  }

  // The watchlist view reads the live list, so removing a movie drops its card.
  const isWatchlist = storedResponse?.kind === 'watchlist'
  const response = useMemo(() => (
    isWatchlist ? withSavedMovies(storedResponse, watchlist) : storedResponse
  ), [isWatchlist, storedResponse, watchlist])

  const examples = useMemo(
    () => getExampleSearches(mode, expandedCatalog),
    [expandedCatalog, mode],
  )

  useEffect(() => () => searchRequests.current.cancel(), [])

  // Bring the loading state, then the results, into view: they sit below the
  // search form, so on most screens a search would otherwise look ignored.
  useEffect(() => {
    if (!loading && !storedResponse) return
    const section = resultsSection.current
    if (section && needsScrollToResults(section.getBoundingClientRect().top, window.innerHeight)) {
      section.scrollIntoView({ block: 'start' })
    }
  }, [loading, storedResponse])

  useEffect(() => {
    if (error) errorMessage.current?.scrollIntoView({ block: 'nearest' })
  }, [error])

  function clearResults() {
    searchRequests.current.cancel()
    setLoading(false)
    setResponse(null)
    setError('')
  }

  /**
   * Posts to a results endpoint, replacing whatever is on screen. Only the
   * latest request may update the page.
   */
  async function requestResults(path, payload, failureMessage, onResults) {
    const requestTracker = searchRequests.current
    const controller = requestTracker.start()
    setLoading(true)
    setError('')
    setResponse(null)

    try {
      const res = await fetch(`${API}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        signal: controller.signal,
      })
      if (!res.ok) throw new Error('Request failed')
      const body = await res.json()
      if (!requestTracker.isActive(controller)) return
      setVisibleVibeResults(INITIAL_VIBE_RESULTS)
      setResponse(body)
      onResults(body)
    } catch (requestError) {
      if (requestError.name !== 'AbortError' && requestTracker.isActive(controller)) {
        setError(failureMessage)
      }
    } finally {
      if (requestTracker.isActive(controller)) {
        requestTracker.finish(controller)
        setLoading(false)
      }
    }
  }

  async function runSearch(searchQuery, searchMode = mode, referenceMovie = null) {
    const { query: cleanedQuery, error: validationError } = validateSearchQuery(
      searchQuery,
      searchMode,
    )
    if (validationError) {
      clearResults()
      setError(validationError)
      return
    }
    const apiSearchMode = getApiSearchMode(searchMode, referenceMovie)

    setQuery(cleanedQuery)
    await requestResults(
      '/api/search',
      {
        query: cleanedQuery,
        limit: apiSearchMode === 'vibe' ? MAX_VIBE_RESULTS : TITLE_RESULT_LIMIT,
        mode: apiSearchMode,
        ...(referenceMovie ? { reference_movie: referenceMovie } : {}),
      },
      'We could not search CineDNA right now. Try again in a moment.',
      (body) => {
        const resolvedMode = getResponseMode(searchMode, body.ai_provider)
        setResponseMode(resolvedMode)
        setMode(resolvedMode)
        rememberSearch(cleanedQuery, resolvedMode, referenceMovie)
      },
    )
  }

  async function runForYou({ liked, disliked }) {
    if (liked.length === 0) return
    await requestResults(
      '/api/for-you',
      { liked, disliked, limit: MAX_VIBE_RESULTS },
      'We could not build your picks right now. Try again in a moment.',
      () => setResponseMode('vibe'),
    )
  }

  async function submitSearch(event) {
    event?.preventDefault()
    // Put the on-screen keyboard away so it does not cover the results.
    if (window.matchMedia('(pointer: coarse)').matches) searchInput.current?.blur()
    await runSearch(query)
  }

  function searchMoreLike(movie) {
    const nextQuery = `Like ${movie.title}, but show me a different movie with similar DNA`
    setMode('vibe')
    return runSearch(nextQuery, 'vibe', movie)
  }

  function replaySearch(item) {
    setMode(item.mode)
    runSearch(item.query, item.mode, item.referenceMovie || null)
  }

  function chooseMode(nextMode) {
    clearResults()
    setMode(nextMode)
    setQuery(nextMode === 'title' ? '' : DEFAULT_VIBE_QUERY)
  }

  function selectMode(nextMode) {
    // Tapping the tab that is already open should not erase what was typed.
    if (nextMode !== mode) chooseMode(nextMode)
  }

  function handleModeKeyDown(event) {
    const nextMode = getSearchModeFromTabKey(mode, event.key)
    if (!nextMode) return

    event.preventDefault()
    selectMode(nextMode)
    requestAnimationFrame(() => modeButtons.current[nextMode]?.focus())
  }

  function editSearch() {
    setResponse(null)
    setError('')
    requestAnimationFrame(() => {
      searchInput.current?.focus()
      searchInput.current?.select()
    })
  }

  function showWatchlist() {
    clearResults()
    setResponseMode('vibe')
    setResponse(WATCHLIST_RESPONSE)
  }

  function showHomeSections() {
    // These links point at sections that results replace. Put the sections back
    // before the browser follows the link.
    searchRequests.current.cancel()
    flushSync(() => {
      setLoading(false)
      setResponse(null)
      setError('')
    })
  }

  function showAllResults() {
    setVisibleVibeResults(MAX_VIBE_RESULTS)
  }

  // Removing a watchlist card also removes its focused button.
  function keepResultsFocus() {
    requestAnimationFrame(() => {
      if (document.activeElement === document.body) {
        resultsHeading.current?.focus({ preventScroll: true })
      }
    })
  }

  return {
    query,
    setQuery,
    mode,
    loading,
    error,
    examples,
    recentSearches,
    response,
    storedResponse,
    responseMode,
    isWatchlist,
    visibleVibeResults,
    refs: { searchInput, resultsSection, resultsHeading, errorMessage, modeButtons },
    runSearch,
    runForYou,
    submitSearch,
    searchMoreLike,
    replaySearch,
    chooseMode,
    selectMode,
    handleModeKeyDown,
    editSearch,
    showWatchlist,
    showHomeSections,
    showAllResults,
    keepResultsFocus,
  }
}
