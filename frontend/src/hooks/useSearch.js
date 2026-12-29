import { useEffect, useMemo, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { API, LIVE_SITE, PREVIEW_ONLY, fetchWithRetry } from '../api.js'
import { parseMovieProfileLink } from '../movieLinks.js'
import { createRequestTracker } from '../requestTracker.js'
import {
  FOR_YOU_FALLBACK_LIMIT,
  INITIAL_VIBE_RESULTS,
  MAX_VIBE_RESULTS,
  TITLE_RESULT_LIMIT,
  VIBE_RESULTS_STEP,
  WATCHLIST_RESPONSE,
  withSavedMovies,
} from '../resultsView.js'
import { getSearchExitHref, getSearchHref, parseSearchLink } from '../searchLinks.js'
import {
  getApiSearchMode,
  getExampleSearches,
  getResponseMode,
  getSearchModeFromTabKey,
  validateSearchQuery,
} from '../searchRouting.js'
import { canStepBackFromProfile, needsScrollToResults } from '../viewNavigation.js'
import { pickPageSuggestions, readLastShown, rememberShown } from '../vibePrompts.js'
import { useRecentSearches } from './useRecentSearches.js'

/** Shown while a request waits for the free host to wake up or redeploy. */
const WAKING_NOTICE = 'Waking up the CineDNA server. The first search after a quiet spell can take up to a minute.'

/** Preview builds cannot reach the API, so search points people to the live site. */
const PREVIEW_SEARCH_ERROR = {
  message: 'Search does not work inside this preview, because it blocks connections to the CineDNA server.',
  link: { href: LIVE_SITE, label: 'Open CineDNA to search' },
}

/** The search the current history entry stands for. */
function readUrlSearch() {
  const link = parseSearchLink(window.location.search)
  if (!link) return null
  // "More like this" also names a movie, which only the history entry holds.
  return { ...link, referenceMovie: window.history.state?.cinednaSearch?.referenceMovie ?? null }
}

function searchKey(search) {
  if (!search) return null
  const { query, mode, referenceMovie } = search
  return JSON.stringify([query, mode, referenceMovie?.title ?? null, referenceMovie?.year ?? null])
}

/** True when the page was opened from a shared movie link, which outranks ?q=. */
function arrivedByMovieLink() {
  return Boolean(parseMovieProfileLink(window.location.search))
    && !canStepBackFromProfile(window.history.state)
}

/**
 * Everything behind the search box and the results below it: the query, the
 * active tab, the request in flight and whatever it returned. The watchlist is
 * shown through the same results area, so it lives here too.
 */
export function useSearch({ watchlist, expandedCatalog }) {
  const [linkedSearch] = useState(() => (arrivedByMovieLink() ? null : readUrlSearch()))
  // Picked once per page load, so nothing shifts while the page is open.
  const [suggestions] = useState(() => pickPageSuggestions(Math.random, readLastShown()))
  const [query, setQuery] = useState(linkedSearch?.query ?? suggestions.query)
  const [mode, setMode] = useState(linkedSearch?.mode ?? 'vibe')
  const [loading, setLoading] = useState(false)
  const [storedResponse, setResponse] = useState(null)
  const [responseMode, setResponseMode] = useState('vibe')
  const [visibleVibeResults, setVisibleVibeResults] = useState(INITIAL_VIBE_RESULTS)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const { recentSearches, rememberSearch } = useRecentSearches()
  const searchRequests = useRef(null)
  const searchInput = useRef(null)
  const resultsSection = useRef(null)
  const resultsHeading = useRef(null)
  const errorMessage = useRef(null)
  const modeButtons = useRef({})
  // Set when the control that started a search is about to disappear.
  const focusResultsPending = useRef(false)
  // The search in the URL that the results area currently reflects.
  const shownUrlSearch = useRef(null)
  const onHistoryChange = useRef(null)

  if (searchRequests.current === null) {
    searchRequests.current = createRequestTracker()
  }

  // The watchlist view reads the live list, so removing a movie drops its card.
  const isWatchlist = storedResponse?.kind === 'watchlist'
  const response = useMemo(() => (
    isWatchlist ? withSavedMovies(storedResponse, watchlist) : storedResponse
  ), [isWatchlist, storedResponse, watchlist])

  const examples = useMemo(
    () => getExampleSearches(mode, expandedCatalog, suggestions.examples),
    [expandedCatalog, mode, suggestions],
  )

  useEffect(() => rememberShown(suggestions), [suggestions])

  useEffect(() => () => searchRequests.current.cancel(), [])

  // Runs the search in a shared link, then keeps up with Back and Forward.
  useEffect(() => {
    if (arrivedByMovieLink()) {
      // Otherwise closing the movie would leave a search in the URL that never ran.
      window.history.replaceState(window.history.state, '', getSearchExitHref(window.location.href))
    } else if (!parseMovieProfileLink(window.location.search)) {
      // Not guarded to once: a remount cancels the first request, so send it again.
      const search = readUrlSearch()
      if (search) runUrlSearch(search)
    }
    const handlePopState = () => onHistoryChange.current()
    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [])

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

  useEffect(() => {
    if (!focusResultsPending.current || loading || !(storedResponse || error)) return
    focusResultsPending.current = false
    // Leave focus alone if the person has moved on while waiting.
    if (document.activeElement !== document.body) return
    const target = storedResponse ? resultsHeading.current : searchInput.current
    target?.focus({ preventScroll: true })
  }, [loading, storedResponse, error])

  /** Puts a search the person made into the address bar and history. */
  function recordSearch(search, replace) {
    const sameEntry = searchKey(readUrlSearch()) === searchKey(search)
    const state = { cinednaSearch: { referenceMovie: search.referenceMovie } }
    const href = getSearchHref(window.location.href, search)
    window.history[replace || sameEntry ? 'replaceState' : 'pushState'](state, '', href)
    shownUrlSearch.current = searchKey(search)
  }

  /** For views that are not the search in the URL: take it out, keeping Back. */
  function leaveSearchUrl() {
    shownUrlSearch.current = null
    if (!new URLSearchParams(window.location.search).has('q')) return false
    window.history.pushState(null, '', getSearchExitHref(window.location.href))
    return true
  }

  function runUrlSearch(search) {
    shownUrlSearch.current = searchKey(search)
    setMode(search.mode)
    runSearch(search.query, search.mode, search.referenceMovie, { fromUrl: true })
  }

  onHistoryChange.current = () => {
    const search = readUrlSearch()
    // Opening and closing a movie moves through history without changing this.
    if (searchKey(search) === shownUrlSearch.current) return
    // Focus inside the old results would be lost with them.
    const hadFocus = resultsSection.current?.contains(document.activeElement)
    if (search) {
      runUrlSearch(search)
      if (hadFocus) focusResultsPending.current = true
      return
    }
    shownUrlSearch.current = null
    searchRequests.current.cancel()
    setLoading(false)
    setResponse(null)
    setError('')
    setMode('vibe')
    setQuery(suggestions.query)
    if (hadFocus) requestAnimationFrame(() => searchInput.current?.focus({ preventScroll: true }))
  }

  function clearResults() {
    leaveSearchUrl()
    searchRequests.current.cancel()
    setLoading(false)
    setResponse(null)
    setError('')
  }

  /**
   * Posts to a results endpoint, replacing whatever is on screen. Only the
   * latest request may update the page.
   */
  async function requestResults(path, payload, failureMessage, onResults, fallbackPayload = null) {
    const requestTracker = searchRequests.current
    const controller = requestTracker.start()
    focusResultsPending.current = false
    setLoading(true)
    setError('')
    setNotice('')
    setResponse(null)

    if (PREVIEW_ONLY) {
      requestTracker.finish(controller)
      setLoading(false)
      setError(PREVIEW_SEARCH_ERROR)
      return
    }

    const post = (body) => fetchWithRetry(`${API}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal: controller.signal,
    }, {
      onRetry: () => {
        if (requestTracker.isActive(controller)) setNotice(WAKING_NOTICE)
      },
    })

    try {
      let res = await post(payload)
      // The server rejected the request's shape or size: try the smaller one.
      if (res.status === 422 && fallbackPayload) res = await post(fallbackPayload)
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
        setNotice('')
      }
    }
  }

  async function runSearch(
    searchQuery,
    searchMode = mode,
    referenceMovie = null,
    { fromUrl = false, replace = false } = {},
  ) {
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
    // Written before the request, so the address matches the loading screen.
    if (!fromUrl) recordSearch({ query: cleanedQuery, mode: searchMode, referenceMovie }, replace)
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
    if (loading || liked.length === 0) return
    leaveSearchUrl()
    await requestResults(
      '/api/for-you',
      { liked, disliked, limit: MAX_VIBE_RESULTS },
      'We could not build your picks right now. Try again in a moment.',
      () => setResponseMode('vibe'),
      { liked, disliked, limit: FOR_YOU_FALLBACK_LIMIT },
    )
  }

  async function submitSearch(event) {
    event?.preventDefault()
    // The button stays focusable while loading, so ignore it here instead.
    if (loading) return
    // Put the on-screen keyboard away so it does not cover the results.
    if (window.matchMedia('(pointer: coarse)').matches) searchInput.current?.blur()
    await runSearch(query)
  }

  function searchMoreLike(movie, options) {
    const nextQuery = `Like ${movie.title}, but show me a different movie with similar DNA`
    setMode('vibe')
    return runSearchThenFocus(nextQuery, 'vibe', movie, options)
  }

  // For controls that unmount on use: focus follows to the results.
  function runSearchThenFocus(...args) {
    const request = runSearch(...args)
    // Set after the request starts, which clears any earlier claim.
    focusResultsPending.current = true
    return request
  }

  function runProgramme(prompt) {
    return runSearchThenFocus(prompt, 'vibe')
  }

  function replaySearch(item) {
    setMode(item.mode)
    runSearchThenFocus(item.query, item.mode, item.referenceMovie || null)
  }

  function chooseMode(nextMode) {
    clearResults()
    setMode(nextMode)
    setQuery(nextMode === 'title' ? '' : suggestions.query)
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

  function focusInput() {
    requestAnimationFrame(() => {
      searchInput.current?.focus()
      searchInput.current?.select()
    })
  }

  // The button that asks for this unmounts with the results.
  function describeVibe() {
    chooseMode('vibe')
    focusInput()
  }

  function editSearch() {
    leaveSearchUrl()
    setResponse(null)
    setError('')
    focusInput()
  }

  function showWatchlist() {
    clearResults()
    setResponseMode('vibe')
    setResponse(WATCHLIST_RESPONSE)
  }

  function showHomeSections(event) {
    // These links point at sections that results replace. Put the sections back
    // before the browser follows the link.
    searchRequests.current.cancel()
    flushSync(() => {
      setLoading(false)
      setResponse(null)
      setError('')
    })
    if (leaveSearchUrl()) {
      // Follow the link onto the entry just added, so Back needs only one press.
      event.preventDefault()
      window.location.replace(event.currentTarget.getAttribute('href'))
    }
  }

  // Reveals the next page of results and moves focus to its first title.
  function showAllResults() {
    const titleLinks = () => resultsSection.current?.querySelectorAll('.movie-grid .movie-title-link') ?? []
    const shownBefore = titleLinks().length
    flushSync(() => setVisibleVibeResults((current) => current + VIBE_RESULTS_STEP))
    titleLinks()[shownBefore]?.focus()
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
    notice,
    examples,
    placeholders: mode === 'title' ? examples : suggestions.placeholders,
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
    runProgramme,
    replaySearch,
    describeVibe,
    selectMode,
    handleModeKeyDown,
    editSearch,
    showWatchlist,
    showHomeSections,
    showAllResults,
    keepResultsFocus,
  }
}
