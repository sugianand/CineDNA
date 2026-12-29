// Import order here sets the order of the component stylesheets in the bundle.
import { useEffect } from 'react'
import MovieProfileDialog from './MovieProfileDialog.jsx'
import TrendingRow from './TrendingRow.jsx'
import SiteHeader from './SiteHeader.jsx'
import SearchResults from './SearchResults.jsx'
import LoadingResults from './LoadingResults.jsx'
import SearchHero from './SearchHero.jsx'
import HomeBackdrop from './HomeBackdrop.jsx'
import HomeSections from './HomeSections.jsx'
import SiteFooter from './SiteFooter.jsx'
import './sections.css'
import { API } from './api.js'
import { focusSearchArea } from './dialogFocus.js'
import { useAccountSync } from './hooks/useAccountSync.js'
import { useCatalogStatus } from './hooks/useCatalogStatus.js'
import { useLibrary } from './hooks/useLibrary.js'
import { useMovieProfile } from './hooks/useMovieProfile.js'
import { useSearch } from './hooks/useSearch.js'

function App({ inert = false, focusOnReady = false }) {
  const library = useLibrary()
  const { watchlist, taste } = library
  const account = useAccountSync(watchlist, library.setWatchlist, taste, library.setTaste)
  const expandedCatalog = useCatalogStatus()
  const search = useSearch({ watchlist, expandedCatalog })
  const { loading, response } = search
  const profile = useMovieProfile(focusSearch)

  const isHome = !response && !loading

  function focusSearch() {
    focusSearchArea(search.refs.searchInput.current, window.matchMedia('(pointer: coarse)').matches)
  }

  // The landing page and intro are gone, and focus went with them.
  useEffect(() => {
    if (focusOnReady) focusSearch()
  }, [focusOnReady])

  // Followed by hand: a real hash change would fire popstate and add history.
  function skipToSearch(event) {
    event.preventDefault()
    search.refs.searchInput.current?.focus()
    search.refs.searchInput.current?.scrollIntoView({ block: 'center' })
  }

  function resetTaste() {
    library.resetTaste()
    // The Reset button disappears with the ratings.
    focusSearch()
  }

  function toggleWatchlist(movie) {
    library.toggleWatchlist(movie)
    if (search.isWatchlist) search.keepResultsFocus()
  }

  function findMoreLike(movie) {
    const replace = profile.leaveMovie()
    search.searchMoreLike(movie, { replace })
  }

  return (
    <div className="app-shell" inert={inert}>
      <a className="skip-link" href="#search-panel" onClick={skipToSearch}>Skip to search</a>

      <SiteHeader
        account={account}
        watchlistCount={watchlist.length}
        expandedCatalog={expandedCatalog}
        onShowHomeSections={search.showHomeSections}
        onShowWatchlist={search.showWatchlist}
      />

      <main>
        {/* The hero keeps its place in the tree, so typed text and focus survive a search. */}
        <div className={`stage${isHome ? ' is-home' : ''}`}>
          {isHome && <HomeBackdrop />}
          <SearchHero
            mode={search.mode}
            query={search.query}
            loading={loading}
            examples={search.examples}
            placeholders={search.placeholders}
            inputRef={search.refs.searchInput}
            modeButtons={search.refs.modeButtons}
            errorRef={search.refs.errorMessage}
            error={search.error}
            notice={search.notice}
            recentSearches={!response && !loading ? search.recentSearches : []}
            taste={taste}
            onQueryChange={search.setQuery}
            onSubmit={search.submitSearch}
            onSelectMode={search.selectMode}
            onModeKeyDown={search.handleModeKeyDown}
            onExample={search.runSearch}
            onReplay={search.replaySearch}
            onForYou={() => search.runForYou(taste)}
            onResetTaste={resetTaste}
          />
        </div>

        {loading && <LoadingResults sectionRef={search.refs.resultsSection} />}

        {response && !loading && (
          <SearchResults
            sectionRef={search.refs.resultsSection}
            headingRef={search.refs.resultsHeading}
            response={response}
            batch={search.isWatchlist ? null : search.storedResponse}
            responseMode={search.responseMode}
            isWatchlist={search.isWatchlist}
            visibleLimit={search.visibleVibeResults}
            watchlist={watchlist}
            taste={taste}
            onOpen={profile.openMovie}
            onToggleSave={toggleWatchlist}
            onRate={library.rate}
            onStartOver={search.editSearch}
            onDescribeVibe={search.describeVibe}
            onShowAll={search.showAllResults}
          />
        )}

        {isHome && (
          <>
            <TrendingRow api={API} onOpen={(movie) => profile.openMovie(movie, null, 'Trending on TMDB this week.')} />

            <HomeSections onPick={(prompt) => search.runProgramme(prompt)} />
          </>
        )}

        <MovieProfileDialog
          profile={profile}
          watchlist={watchlist}
          taste={taste}
          onToggleSave={toggleWatchlist}
          onRate={library.rate}
          onFindMore={findMoreLike}
        />
      </main>

      <SiteFooter />
    </div>
  )
}

export default App
