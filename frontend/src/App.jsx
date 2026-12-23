import { useEffect, useMemo, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import WhereToWatch from './WhereToWatch.jsx'
import TrendingRow from './TrendingRow.jsx'
import Logo from './Logo.jsx'
import AccountMenu from './AccountMenu.jsx'
import { createLibrarySync, getSupabase, loadAuthConfig } from './account.js'
import FeaturePick from './FeaturePick.jsx'
import LoadingSteps from './LoadingSteps.jsx'
import { DetailsBackdrop, DetailsBody, DetailsFacts, useMovieDetails } from './MovieDetails.jsx'
import {
  ArrowRight,
  Brain,
  Clock3,
  Dna,
  Film,
  Flame,
  Heart,
  Laugh,
  Rocket,
  Search,
  Sparkles,
  Bookmark,
  BookmarkCheck,
  ThumbsDown,
  ThumbsUp,
  Wand2,
  X,
} from 'lucide-react'
import { clearTaste, loadTaste, rateMovie, ratingFor, storeTaste } from './taste.js'
import { isSaved, loadWatchlist, storeWatchlist, toggleSaved } from './watchlist.js'
import { getRecentSearchKey, parseRecentSearches, updateRecentSearches } from './searchHistory.js'
import {
  getAppHomeHref,
  getMovieProfileExitHref,
  getMovieProfileHref,
  parseMovieProfileLink,
} from './movieLinks.js'
import {
  getApiSearchMode,
  getEmptyResultsCopy,
  getIntentHighlights,
  getResponseMode,
  getSearchModeFromTabKey,
  MAX_SEARCH_QUERY_LENGTH,
  validateSearchQuery,
} from './searchRouting.js'
import { createRequestTracker } from './requestTracker.js'
import {
  canStepBackFromProfile,
  needsScrollToResults,
  profileHistoryState,
} from './viewNavigation.js'
import {
  TMDB_ATTRIBUTION_NOTICE,
  TMDB_HOME_URL,
  TMDB_LOGO_URL,
} from './tmdbAttribution.js'
import {
  focusFirstDialogControl,
  handleDialogKeyDown,
  restoreDialogFocus,
} from './dialogFocus.js'

const API = import.meta.env.VITE_API_URL || ''
const RECENT_SEARCHES_KEY = 'cinedna:recent-searches'

function prettyTrait(name) {
  return name
    .split('_')
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ')
}

function loadRecentSearches() {
  try {
    return parseRecentSearches(localStorage.getItem(RECENT_SEARCHES_KEY))
  } catch {
    return []
  }
}

const SAVE_DELAY_MS = 800
const SIGN_OUT_SAVE_LIMIT_MS = 3000

// Optional accounts. `client` stays null unless the backend has auth set up.
function useAccountSync(watchlist, setWatchlist, taste, setTaste) {
  const [client, setClient] = useState(null)
  const [user, setUser] = useState(null)
  const [syncStatus, setSyncStatus] = useState('syncing')
  const library = useRef(null)
  const librarySync = useRef(null)
  const userId = user?.id ?? null

  useEffect(() => {
    let active = true
    let subscription

    async function connect() {
      const config = await loadAuthConfig(API)
      if (!config || !active) return
      const supabase = await getSupabase(config)
      if (!active) return
      subscription = supabase.auth.onAuthStateChange((_event, session) => {
        if (active) setUser(session?.user ?? null)
      }).data.subscription
      setClient(supabase)
      const { data } = await supabase.auth.getSession()
      if (active) setUser(data.session?.user ?? null)
    }

    // If accounts cannot load, the app carries on without them.
    connect().catch(() => {})
    return () => {
      active = false
      subscription?.unsubscribe()
    }
  }, [])

  // Declared before the sync effects, so they always read the latest lists.
  useEffect(() => {
    library.current = { watchlist, liked: taste.liked, disliked: taste.disliked }
  }, [watchlist, taste])

  useEffect(() => {
    if (!client || !userId) return undefined
    setSyncStatus('syncing')
    const sync = createLibrarySync({
      client,
      userId,
      getLibrary: () => library.current,
      applyLibrary: (merged) => {
        const saved = storeWatchlist(merged.watchlist)
        const rated = storeTaste({ liked: merged.liked, disliked: merged.disliked })
        library.current = { watchlist: saved, liked: rated.liked, disliked: rated.disliked }
        setWatchlist(saved)
        setTaste(rated)
      },
      onStatus: setSyncStatus,
    })
    librarySync.current = sync
    sync.sync()
    return () => {
      sync.stop()
      librarySync.current = null
    }
  }, [client, userId, setWatchlist, setTaste])

  useEffect(() => {
    if (!librarySync.current) return undefined
    const timer = setTimeout(() => librarySync.current?.sync(), SAVE_DELAY_MS)
    return () => clearTimeout(timer)
  }, [watchlist, taste])

  async function onSignOut() {
    // Send any change still waiting to be saved, without hanging when offline.
    await Promise.race([
      librarySync.current?.sync(),
      new Promise((resolve) => setTimeout(resolve, SIGN_OUT_SAVE_LIMIT_MS)),
    ])
    // Only this device; the watchlist and ratings stay here.
    await client.auth.signOut({ scope: 'local' })
  }

  return { client, user, syncStatus, onSignOut }
}

function MoviePoster({ movie, large = false }) {
  const [failed, setFailed] = useState(false)
  const canShowPoster = Boolean(movie.poster_url) && !failed
  const initials = movie.title
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((word) => word[0])
    .join('')
    .toUpperCase()

  return (
    <div className={`movie-poster${large ? ' movie-poster-large' : ''}`}>
      {canShowPoster ? (
        <img
          src={movie.poster_url}
          alt={`${movie.title} poster`}
          loading="lazy"
          onError={() => setFailed(true)}
        />
      ) : (
        <div className="poster-fallback" aria-label={`No poster available for ${movie.title}`}>
          <Film size={large ? 42 : 30} />
          <strong>{initials || 'CD'}</strong>
          <span>CineDNA</span>
        </div>
      )}
    </div>
  )
}

const INITIAL_VIBE_RESULTS = 12
const MAX_VIBE_RESULTS = 20
const TITLE_RESULT_LIMIT = 6

function App() {
  const [query, setQuery] = useState('Like Interstellar, but darker and less complicated')
  const [mode, setMode] = useState('vibe')
  const [loading, setLoading] = useState(false)
  const [storedResponse, setResponse] = useState(null)
  const [taste, setTaste] = useState(loadTaste)

  const [watchlist, setWatchlist] = useState(loadWatchlist)
  const account = useAccountSync(watchlist, setWatchlist, taste, setTaste)

  // The watchlist view reads the live list, so removing a movie drops its card.
  const isWatchlist = storedResponse?.kind === 'watchlist'
  const response = useMemo(() => (
    isWatchlist
      ? { ...storedResponse, results: watchlist.map((movie) => ({ movie, score: null, why: '' })) }
      : storedResponse
  ), [isWatchlist, storedResponse, watchlist])

  function toggleWatchlist(movie) {
    setWatchlist((current) => toggleSaved(current, movie))
    if (isWatchlist) {
      // Removing a card also removes the focused button; keep keyboard focus nearby.
      requestAnimationFrame(() => {
        if (document.activeElement === document.body) {
          resultsHeading.current?.focus({ preventScroll: true })
        }
      })
    }
  }

  function showWatchlist() {
    searchRequests.current?.cancel?.()
    setLoading(false)
    setError('')
    setResponseMode('vibe')
    setResponse({
      query: 'Watchlist',
      kind: 'watchlist',
      intent: { explanation: 'Movies you saved to watch later. Tap the bookmark again to remove one.' },
    })
  }

  function rate(movie, rating) {
    setTaste((current) => rateMovie(current, movie, rating))
  }

  async function runForYou() {
    if (taste.liked.length === 0) return
    const requestTracker = searchRequests.current
    const controller = requestTracker.start()
    setLoading(true)
    setError('')
    setResponse(null)
    try {
      const res = await fetch(`${API}/api/for-you`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ liked: taste.liked, disliked: taste.disliked, limit: MAX_VIBE_RESULTS }),
        signal: controller.signal,
      })
      if (!res.ok) throw new Error('For you failed')
      const body = await res.json()
      if (!requestTracker.isActive(controller)) return
      setVisibleVibeResults(INITIAL_VIBE_RESULTS)
      setResponse(body)
      setResponseMode('vibe')
    } catch (forYouError) {
      if (forYouError.name !== 'AbortError' && requestTracker.isActive(controller)) {
        setError('We could not build your picks right now. Try again in a moment.')
      }
    } finally {
      if (requestTracker.isActive(controller)) {
        requestTracker.finish(controller)
        setLoading(false)
      }
    }
  }
  const [visibleVibeResults, setVisibleVibeResults] = useState(INITIAL_VIBE_RESULTS)
  const [responseMode, setResponseMode] = useState('vibe')
  const [selected, setSelected] = useState(null)
  const selectedDetails = useMovieDetails(API, selected?.movie ?? null)
  const [profileLoading, setProfileLoading] = useState(false)
  const [profileError, setProfileError] = useState('')
  const [error, setError] = useState('')
  const [expandedCatalog, setExpandedCatalog] = useState(false)
  const [recentSearches, setRecentSearches] = useState(loadRecentSearches)
  const searchRequests = useRef(null)
  const profileRequests = useRef(null)
  const searchInput = useRef(null)
  const resultsSection = useRef(null)
  const resultsHeading = useRef(null)
  const errorMessage = useRef(null)
  const modeButtons = useRef({})
  const profilePanel = useRef(null)
  const profileReturnFocus = useRef(null)

  if (searchRequests.current === null) {
    searchRequests.current = createRequestTracker()
  }

  if (profileRequests.current === null) {
    profileRequests.current = createRequestTracker()
  }

  const examples = useMemo(() => (
    mode === 'title'
      ? expandedCatalog
        ? ['Baahubali', 'RRR', 'Interstellar']
        : ['Interstellar', 'Dune', '3 Idiots']
      : [
          'Like Interstellar, but darker and less complicated',
          'A twisty Indian mystery with dark humor',
          'Fast sci-fi with huge visuals and strong world building',
        ]
  ), [expandedCatalog, mode])

  const discoveryPrompts = useMemo(() => [
    {
      title: 'Mind-bending',
      subtitle: 'Twists, mystery, cerebral stories',
      query: 'A mind-bending mystery with huge plot twists and complex ideas',
      icon: Brain,
    },
    {
      title: 'Indian thrillers',
      subtitle: 'Dark, tense, unpredictable',
      query: 'A dark Indian thriller with mystery, crime, and huge plot twists',
      icon: Flame,
    },
    {
      title: 'Big-screen sci-fi',
      subtitle: 'Worlds worth getting lost in',
      query: 'Epic science fiction with huge visuals, action, and strong world building',
      icon: Rocket,
    },
    {
      title: 'Emotional',
      subtitle: 'Character-first stories that hit hard',
      query: 'An emotional character-driven drama with deep relationships',
      icon: Heart,
    },
    {
      title: 'Actually funny',
      subtitle: 'Lighter, faster, rewatchable',
      query: 'A funny fast-paced comedy with high rewatchability',
      icon: Laugh,
    },
  ], [])

  useEffect(() => {
    let cancelled = false

    fetch(`${API}/api/health`)
      .then((res) => (res.ok ? res.json() : null))
      .then((body) => {
        if (!cancelled) setExpandedCatalog(Boolean(body?.tmdb_enabled))
      })
      .catch(() => {
        if (!cancelled) setExpandedCatalog(false)
      })

    return () => {
      cancelled = true
    }
  }, [])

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

  const profileOpen = Boolean(selected || profileLoading || profileError)
  const profileState = selected
    ? 'profile'
    : profileLoading
      ? 'loading'
      : profileError
        ? 'error'
        : 'closed'

  useEffect(() => {
    if (!profileOpen) return undefined

    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const returnFocus = profileReturnFocus.current

    return () => {
      document.body.style.overflow = previousOverflow
      profileReturnFocus.current = null
      requestAnimationFrame(() => restoreDialogFocus(returnFocus))
    }
  }, [profileOpen])

  useEffect(() => {
    if (profileState === 'closed') return undefined

    const focusFrame = requestAnimationFrame(() => {
      focusFirstDialogControl(profilePanel.current)
    })
    return () => cancelAnimationFrame(focusFrame)
  }, [profileState])

  useEffect(() => {
    let active = true
    const requestTracker = profileRequests.current

    async function restoreMovieLink() {
      requestTracker.cancel()
      const link = parseMovieProfileLink(window.location.search)
      if (!link) {
        setSelected(null)
        setProfileLoading(false)
        setProfileError('')
        return
      }
      const nextController = requestTracker.start()
      rememberProfileFocus()
      setProfileLoading(true)
      setProfileError('')
      try {
        const params = new URLSearchParams({ title: link.title, source: link.source })
        if (link.sourceId) params.set('source_id', link.sourceId)
        if (link.year) params.set('year', String(link.year))
        const res = await fetch(`${API}/api/movie?${params}`, { signal: nextController.signal })
        if (!res.ok) throw new Error('Movie not found')
        const movie = await res.json()
        if (active && requestTracker.isActive(nextController)) {
          setSelected({ movie, score: null, why: 'Movie DNA profile' })
        }
      } catch (error) {
        if (error.name !== 'AbortError' && active && requestTracker.isActive(nextController)) {
          setSelected(null)
          setProfileError('Could not load this movie. Try searching for its title again.')
        }
      } finally {
        if (active && requestTracker.isActive(nextController)) {
          requestTracker.finish(nextController)
          setProfileLoading(false)
        }
      }
    }

    window.addEventListener('popstate', restoreMovieLink)
    restoreMovieLink()
    return () => {
      active = false
      requestTracker.cancel()
      window.removeEventListener('popstate', restoreMovieLink)
    }
  }, [])

  function openMovie(movie, score, why) {
    rememberProfileFocus()
    profileRequests.current.cancel()
    const target = getMovieProfileHref(movie, window.location.search)
    window.history.pushState(profileHistoryState(), '', target)
    setProfileError('')
    setProfileLoading(false)
    setSelected({ movie, score, why })
  }

  function closeMovie() {
    profileRequests.current.cancel()
    if (canStepBackFromProfile(window.history.state)) {
      // Leave no extra entry behind, so the next Back press does something.
      window.history.back()
    } else {
      window.history.replaceState(null, '', getMovieProfileExitHref(window.location.href))
    }
    setSelected(null)
    setProfileError('')
    setProfileLoading(false)
  }

  function rememberProfileFocus() {
    if (profilePanel.current) return
    const active = document.activeElement
    if (active && active !== document.body) profileReturnFocus.current = active
  }

  function rememberSearch(searchQuery, searchMode, referenceMovie = null) {
    setRecentSearches((current) => {
      const next = updateRecentSearches(current, searchQuery, searchMode, referenceMovie)
      try {
        localStorage.setItem(RECENT_SEARCHES_KEY, JSON.stringify(next))
      } catch {
        // Search still works when browser storage is unavailable.
      }
      return next
    })
  }

  async function runSearch(searchQuery, searchMode = mode, referenceMovie = null) {
    const { query: cleanedQuery, error: validationError } = validateSearchQuery(
      searchQuery,
      searchMode,
    )
    if (validationError) {
      searchRequests.current.cancel()
      setLoading(false)
      setResponse(null)
      setError(validationError)
      return
    }
    const apiSearchMode = getApiSearchMode(searchMode, referenceMovie)

    const requestTracker = searchRequests.current
    const controller = requestTracker.start()

    setQuery(cleanedQuery)
    setLoading(true)
    setError('')
    setResponse(null)

    try {
      const res = await fetch(`${API}/api/search`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          query: cleanedQuery,
          limit: apiSearchMode === 'vibe' ? MAX_VIBE_RESULTS : TITLE_RESULT_LIMIT,
          mode: apiSearchMode,
          ...(referenceMovie ? { reference_movie: referenceMovie } : {}),
        }),
        signal: controller.signal,
      })

      if (!res.ok) throw new Error('Search failed')
      const body = await res.json()
      if (!requestTracker.isActive(controller)) return
      const resolvedMode = getResponseMode(searchMode, body.ai_provider)
      setVisibleVibeResults(INITIAL_VIBE_RESULTS)
      setResponse(body)
      setResponseMode(resolvedMode)
      setMode(resolvedMode)
      rememberSearch(cleanedQuery, resolvedMode, referenceMovie)
    } catch (searchError) {
      if (searchError.name !== 'AbortError' && requestTracker.isActive(controller)) {
        setError('We could not search CineDNA right now. Try again in a moment.')
      }
    } finally {
      if (requestTracker.isActive(controller)) {
        requestTracker.finish(controller)
        setLoading(false)
      }
    }
  }

  async function searchMovies(event) {
    event?.preventDefault()
    // Put the on-screen keyboard away so it does not cover the results.
    if (window.matchMedia('(pointer: coarse)').matches) searchInput.current?.blur()
    await runSearch(query)
  }

  async function findMoreLike(movie) {
    const nextQuery = `Like ${movie.title}, but show me a different movie with similar DNA`
    setMode('vibe')
    window.history.replaceState(null, '', getMovieProfileExitHref(window.location.href))
    setSelected(null)
    await runSearch(nextQuery, 'vibe', movie)
  }

  function replaySearch(item) {
    setMode(item.mode)
    runSearch(item.query, item.mode, item.referenceMovie || null)
  }

  function selectMode(nextMode) {
    // Tapping the tab that is already open should not erase what was typed.
    if (nextMode !== mode) chooseMode(nextMode)
  }

  function chooseMode(nextMode) {
    searchRequests.current.cancel()
    setLoading(false)
    setMode(nextMode)
    setResponse(null)
    setError('')
    if (nextMode === 'title') {
      setQuery('')
    } else {
      setQuery('Like Interstellar, but darker and less complicated')
    }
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

  const showFeature = responseMode === 'vibe' && !isWatchlist && (response?.results.length ?? 0) > 1
  const visibleResults = responseMode === 'vibe' && !isWatchlist
    ? response?.results.slice(showFeature ? 1 : 0, visibleVibeResults)
    : response?.results
  const remainingResults = (response?.results.length ?? 0) - (visibleResults?.length ?? 0) - (showFeature ? 1 : 0)

  const emptyResultsCopy = isWatchlist
    ? { heading: 'Your watchlist is empty', description: 'Tap the bookmark on any movie to save it here for later.', action: 'Find something to watch' }
    : response
    ? getEmptyResultsCopy(responseMode, response.intent)
    : null
  const intentHighlights = responseMode === 'vibe' && response && !isWatchlist
    ? getIntentHighlights(response.intent)
    : []

  return (
    <main className="app-shell">
      <header className="site-header">
        <a
          className="brand"
          href={getAppHomeHref(window.location.href)}
          aria-label="CineDNA home"
        >
          <Logo size={36} />
          <span>CineDNA</span>
        </a>
        <nav className="top-nav" aria-label="Primary navigation">
          <a href="#discover" onClick={showHomeSections}>Discover</a>
          <a href="#how-it-works" onClick={showHomeSections}>How it works</a>
        </nav>
        <button type="button" className="watchlist-link" onClick={showWatchlist}>
          <Bookmark size={16} /> Watchlist{watchlist.length > 0 ? ` (${watchlist.length})` : ''}
        </button>
        {account.client && <AccountMenu {...account} />}
        <span className="catalog-pill">
          <span className={`catalog-dot ${expandedCatalog ? 'catalog-dot-live' : ''}`} />
          {expandedCatalog ? 'Expanded catalog live' : 'CineDNA catalog'}
        </span>
      </header>

      <section className="hero">
        <h1>What do you feel like watching?</h1>
        <p>Describe a mood, a vibe or a movie you loved. CineDNA reads what you’re after and finds films that feel the same.</p>

        <div className="search-mode-switch" role="tablist" aria-label="Search type">
          <button
            id="search-mode-vibe"
            ref={(button) => { modeButtons.current.vibe = button }}
            type="button"
            role="tab"
            aria-selected={mode === 'vibe'}
            aria-controls="search-panel"
            tabIndex={mode === 'vibe' ? 0 : -1}
            className={mode === 'vibe' ? 'active' : ''}
            onClick={() => selectMode('vibe')}
            onKeyDown={handleModeKeyDown}
          >
            <Sparkles size={15} /> Describe a vibe
          </button>
          <button
            id="search-mode-title"
            ref={(button) => { modeButtons.current.title = button }}
            type="button"
            role="tab"
            aria-selected={mode === 'title'}
            aria-controls="search-panel"
            tabIndex={mode === 'title' ? 0 : -1}
            className={mode === 'title' ? 'active' : ''}
            onClick={() => selectMode('title')}
            onKeyDown={handleModeKeyDown}
          >
            <Film size={15} /> Find a movie
          </button>
        </div>

        <form
          id="search-panel"
          role="tabpanel"
          aria-labelledby={`search-mode-${mode}`}
          onSubmit={searchMovies}
          className="search-box"
        >
          <Search size={20} />
          <input
            ref={searchInput}
            value={query}
            aria-label={mode === 'title' ? 'Search for a movie title' : 'Describe the movie you want'}
            placeholder={mode === 'title' ? 'Search Baahubali, RRR, Parasite…' : 'Try: a dark Indian mystery with huge plot twists'}
            onChange={(event) => setQuery(event.target.value)}
            autoComplete="off"
            minLength={mode === 'vibe' ? 3 : 1}
            maxLength={MAX_SEARCH_QUERY_LENGTH}
          />
          <button disabled={loading || query.trim().length < (mode === 'vibe' ? 3 : 1)}>
            {loading ? 'Analyzing…' : mode === 'title' ? 'Search title' : 'Find my movie'}
          </button>
        </form>

        <div className="examples" aria-label="Example searches">
          {examples.map((example) => (
            <button key={example} onClick={() => runSearch(example)}>{example}</button>
          ))}
        </div>

        {recentSearches.length > 0 && !response && !loading && (
          <div className="recent-searches">
            <span><Clock3 size={13} /> Recent</span>
            <div>
              {recentSearches.slice(0, 3).map((item) => (
                <button
                  key={getRecentSearchKey(item)}
                  onClick={() => replaySearch(item)}
                  title={`${item.query} · ${item.mode === 'title' ? 'Title search' : 'Vibe search'}`}
                >
                  {item.referenceMovie?.year > 0
                    ? `Like ${item.referenceMovie.title} (${item.referenceMovie.year})`
                    : item.query}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="taste-bar">
          <span className="taste-count">
            <ThumbsUp size={14} /> {taste.liked.length} liked · <ThumbsDown size={14} /> {taste.disliked.length} passed
          </span>
          <button
            type="button"
            className="for-you-button"
            disabled={loading || taste.liked.length === 0}
            onClick={runForYou}
            title={taste.liked.length === 0 ? 'Thumbs-up a few movies to unlock picks for you' : 'Recommendations from your ratings'}
          >
            <Wand2 size={15} /> {taste.liked.length === 0 ? 'Like movies to unlock For you' : 'For you'}
          </button>
          {(taste.liked.length > 0 || taste.disliked.length > 0) && (
            <button type="button" className="taste-reset" onClick={() => setTaste(clearTaste())}>Reset</button>
          )}
        </div>

        {error && <p ref={errorMessage} className="error" role="alert">{error}</p>}
      </section>

      {loading && (
        <section ref={resultsSection} className="results" aria-live="polite" aria-busy="true">
          <LoadingSteps />
          <div className="movie-grid">
            {[0, 1, 2].map((item) => (
              <div className="movie-card skeleton-card" key={item} aria-hidden="true">
                <div className="skeleton skeleton-poster" />
                <div className="movie-card-body">
                  <div className="skeleton skeleton-title" />
                  <div className="skeleton skeleton-line" />
                  <div className="skeleton skeleton-line short" />
                  <div className="skeleton skeleton-tags" />
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {response && !loading && (
        <section ref={resultsSection} className="results">
          <div className="intent-card">
            <span>{responseMode === 'title' ? 'Title search summary' : 'How we interpreted your search'}</span>
            <p>{response.intent.explanation}</p>
            {intentHighlights.length > 0 && (
              <ul className="intent-highlights" aria-label="Interpreted search details">
                {intentHighlights.map(({ label, kind }) => (
                  <li className={`intent-highlight intent-highlight-${kind}`} key={`${kind}-${label}`}>
                    {label}
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="results-heading">
            <div>
              <span className="section-kicker">
                {responseMode === 'title' ? 'TITLE RESULTS' : 'DNA MATCHES'}
              </span>
              <h2 ref={resultsHeading} tabIndex={-1}>
                {isWatchlist
                  ? `Your watchlist${response.results.length ? ` (${response.results.length})` : ''}`
                  : response.results.length > 0
                  ? responseMode === 'title'
                    ? `${response.results.length} title ${response.results.length === 1 ? 'match' : 'matches'}`
                    : `${response.results.length} movies ranked for your vibe`
                  : responseMode === 'title'
                    ? 'No matching title found'
                    : 'No strong matches yet'}
              </h2>
              {!isWatchlist && responseMode === 'vibe' && response.results.length > INITIAL_VIBE_RESULTS && (
                <p role="status">Showing {visibleResults.length + (showFeature ? 1 : 0)} of {response.results.length} ranked movies</p>
              )}
            </div>
            <button className="start-over" onClick={editSearch}>Start a new search</button>
          </div>

          {showFeature && (
            <FeaturePick
              api={API}
              result={response.results[0]}
              saved={isSaved(watchlist, response.results[0].movie)}
              onOpen={() => openMovie(response.results[0].movie, response.results[0].score, response.results[0].why)}
              onToggleSave={toggleWatchlist}
            />
          )}

          {response.results.length > 0 ? (
            <div className="movie-grid">
              {visibleResults.map(({ movie, score, why }, index) => (
                <article
                  className="movie-card movie-card-clickable"
                  key={`${movie.source || 'cinedna'}-${movie.source_id || movie.title}`}
                  onClick={() => openMovie(movie, score, why)}
                >
                  <div className="poster-shell">
                    <MoviePoster movie={movie} />
                    {why && <div className="poster-why" aria-hidden="true"><p>{why}</p></div>}
                    <div className="poster-rank">#{index + (showFeature ? 2 : 1)}</div>
                    {score != null && (
                      <div className="poster-score">
                        {score}% {responseMode === 'title' ? 'title match' : 'match'}
                      </div>
                    )}
                  </div>

                  <div className="movie-card-body">
                    <div className="movie-card-heading">
                      <div>
                        <h2>
                          <a
                            href={getMovieProfileHref(movie, window.location.search)}
                            className="movie-title-link"
                            onClick={(event) => {
                              event.stopPropagation()
                              if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
                              event.preventDefault()
                              openMovie(movie, score, why)
                            }}
                          >
                            {movie.title}
                          </a>
                        </h2>
                        <div className="meta">{movie.year || 'Year unknown'} · {movie.country} · {movie.genres.join(' / ')}</div>
                      </div>
                      <div className="card-actions">
                        <SaveButton saved={isSaved(watchlist, movie)} movie={movie} onToggle={toggleWatchlist} />
                        <RateButtons movie={movie} rating={ratingFor(taste, movie)} onRate={rate} />
                      </div>
                    </div>


                                        {why && <p className="why">{why}</p>}

                  </div>
                </article>
              ))}
            </div>
          ) : (
            <div className="empty-state">
              <Dna size={30} />
              <h3>{emptyResultsCopy.heading}</h3>
              <p>{emptyResultsCopy.description}</p>
              {responseMode === 'title' ? (
                <button onClick={() => chooseMode('vibe')}>
                  {emptyResultsCopy.action} <ArrowRight size={15} />
                </button>
              ) : (
                <button onClick={editSearch}>
                  {emptyResultsCopy.action} <ArrowRight size={15} />
                </button>
              )}
            </div>
          )}
          {remainingResults > 0 && (
            <div className="more-results">
              <button className="start-over" onClick={() => setVisibleVibeResults(MAX_VIBE_RESULTS)}>
                Show {remainingResults} more {remainingResults === 1 ? 'movie' : 'movies'}
              </button>
            </div>
          )}
        </section>
      )}

      {!response && !loading && (
        <>
          <TrendingRow api={API} onOpen={(movie) => openMovie(movie, null, 'Trending on TMDB this week.')} />

          <section className="discover-section" id="discover">
            <div className="section-heading">
              <div>
                <span className="section-kicker">DISCOVER BY FEELING</span>
                <h2>Not sure what to type?</h2>
              </div>
              <p>Pick a lane. CineDNA will do the rest.</p>
            </div>

            <div className="discovery-grid">
              {discoveryPrompts.map(({ title, subtitle, query: prompt, icon: Icon }) => (
                <button className="discovery-card" key={title} onClick={() => runSearch(prompt, 'vibe')}>
                  <span className="discovery-icon"><Icon size={21} /></span>
                  <span className="discovery-copy">
                    <strong>{title}</strong>
                    <small>{subtitle}</small>
                  </span>
                  <ArrowRight size={17} />
                </button>
              ))}
            </div>
          </section>

          <section className="how-it-works" id="how-it-works" aria-label="How CineDNA works">
            <span className="section-kicker">HOW IT WORKS</span>
            <div className="steps">
              <article><strong>01</strong><h2>Describe a vibe</h2><p>Use normal language, a movie title, a mood, or a mix of all three.</p></article>
              <article><strong>02</strong><h2>Decode the DNA</h2><p>CineDNA maps your request to traits like mystery, pacing, darkness, humor, and spectacle.</p></article>
              <article><strong>03</strong><h2>Find your match</h2><p>Explore ranked movies, inspect their DNA, then branch into more movies like them.</p></article>
            </div>
          </section>
        </>
      )}

      {!selected && (profileLoading || profileError) && (
        <div className="profile-backdrop">
          <section
            ref={profilePanel}
            className="profile-panel"
            role="dialog"
            aria-modal="true"
            aria-label="Movie details"
            onKeyDown={(event) => handleDialogKeyDown(event, event.currentTarget, closeMovie)}
          >
            <button className="profile-close" aria-label="Close movie details" onClick={closeMovie}>
              <X size={20} />
            </button>
            <div className="movie-profile-status" role="status">
              <Dna size={28} />
              <h2>{profileLoading ? 'Loading movie details…' : 'Movie unavailable'}</h2>
              {profileError && <p>{profileError}</p>}
            </div>
          </section>
        </div>
      )}

      {selected && (
        <div
          className="profile-backdrop"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) closeMovie()
          }}
        >
          <section
            ref={profilePanel}
            className="profile-panel"
            role="dialog"
            aria-modal="true"
            aria-labelledby="movie-dna-title"
            onKeyDown={(event) => handleDialogKeyDown(event, event.currentTarget, closeMovie)}
          >
            <button className="profile-close" aria-label="Close Movie DNA profile" onClick={closeMovie}>
              <X size={20} />
            </button>

            <DetailsBackdrop details={selectedDetails} />

            <div className="profile-hero">
              <MoviePoster
                key={selected.movie.source_id || selected.movie.title}
                movie={selected.movie.poster_url || !selectedDetails?.poster_url ? selected.movie : { ...selected.movie, poster_url: selectedDetails.poster_url }}
                large
              />
              <div className="profile-copy">
                {selected.score != null && (
                  <p className="profile-match"><strong>{Math.round(selected.score)}%</strong> match for your search</p>
                )}

                <div className="profile-title-row">
                  <h2 id="movie-dna-title">{selected.movie.title}</h2>
                  <p className="meta">
                    {selected.movie.year || 'Year unknown'} · {selected.movie.country} · {selected.movie.genres.join(' / ')}
                  </p>
                </div>

                <DetailsFacts details={selectedDetails} />
                <p className="profile-summary">{selectedDetails?.overview || selected.movie.summary}</p>
                <p className="profile-why">{selected.why}</p>

                <div className="theme-row">
                  {selected.movie.themes.map((theme) => (
                    <span key={theme}>{theme}</span>
                  ))}
                </div>
              </div>
            </div>

            <div className="profile-rate">
              <SaveButton saved={isSaved(watchlist, selected.movie)} movie={selected.movie} onToggle={toggleWatchlist} labelled />
              <span>Seen it? Rate it to tune your picks</span>
              <RateButtons movie={selected.movie} rating={ratingFor(taste, selected.movie)} onRate={rate} />
            </div>

            <WhereToWatch api={API} movie={selected.movie} />

            <DetailsBody details={selectedDetails} title={selected.movie.title} />

            <div className="dna-section-heading">
              <h3>Movie DNA</h3>
              <p>How strongly each trait shows up, from 0 to 100.</p>
            </div>

            <div className="dna-grid">
              {Object.entries(selected.movie.dimensions)
                .sort((a, b) => b[1] - a[1])
                .map(([name, value]) => (
                  <div className="dna-trait" key={name}>
                    <div className="dna-trait-label">
                      <span>{prettyTrait(name)}</span>
                      <strong>{value}</strong>
                    </div>
                    <div className="dna-track" aria-label={`${prettyTrait(name)}: ${value} out of 100`}>
                      <div className="dna-fill" style={{ width: `${value}%` }} />
                    </div>
                  </div>
                ))}
            </div>

            <button className="similar-button" onClick={() => findMoreLike(selected.movie)}>
              Find more like {selected.movie.title} <ArrowRight size={17} />
            </button>
          </section>
        </div>
      )}

      <footer className="site-footer" aria-label="Credits and site information">
        <span className="site-footer-tagline">CineDNA · Movie discovery by feeling.</span>
        <section className="tmdb-attribution" aria-label="TMDB data credits">
          <strong>Data credits</strong>
          <a href={TMDB_HOME_URL} target="_blank" rel="noreferrer">
            <img src={TMDB_LOGO_URL} alt="The Movie Database (TMDB)" />
          </a>
          <span>{TMDB_ATTRIBUTION_NOTICE}</span>
        </section>
      </footer>
    </main>
  )
}

export default App

function RateButtons({ movie, rating, onRate }) {
  return (
    <div className="rate-buttons" role="group" aria-label={`Rate ${movie.title}`}>
      <button
        type="button"
        className={rating === 'up' ? 'rated-up' : ''}
        aria-pressed={rating === 'up'}
        aria-label={`Like ${movie.title}`}
        onClick={(event) => { event.stopPropagation(); onRate(movie, 'up') }}
      >
        <ThumbsUp size={16} />
      </button>
      <button
        type="button"
        className={rating === 'down' ? 'rated-down' : ''}
        aria-pressed={rating === 'down'}
        aria-label={`Not for me: ${movie.title}`}
        onClick={(event) => { event.stopPropagation(); onRate(movie, 'down') }}
      >
        <ThumbsDown size={16} />
      </button>
    </div>
  )
}


function SaveButton({ movie, saved, onToggle, labelled = false }) {
  const Icon = saved ? BookmarkCheck : Bookmark
  return (
    <button
      type="button"
      className={`save-button${saved ? ' is-saved' : ''}${labelled ? ' save-button-labelled' : ''}`}
      aria-pressed={saved}
      aria-label={saved ? `Remove ${movie.title} from watchlist` : `Save ${movie.title} to watchlist`}
      onClick={(event) => { event.stopPropagation(); onToggle(movie) }}
    >
      <Icon size={16} />
      {labelled && <span>{saved ? 'On your watchlist' : 'Save to watchlist'}</span>}
    </button>
  )
}
