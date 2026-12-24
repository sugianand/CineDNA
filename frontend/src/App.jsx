// Import order here sets the order of the component stylesheets in the bundle.
import MovieProfileDialog from './MovieProfileDialog.jsx'
import TrendingRow from './TrendingRow.jsx'
import SiteHeader from './SiteHeader.jsx'
import SearchResults from './SearchResults.jsx'
import LoadingResults from './LoadingResults.jsx'
import SearchHero from './SearchHero.jsx'
import HomeSections from './HomeSections.jsx'
import SiteFooter from './SiteFooter.jsx'
import './sections.css'
import { API } from './api.js'
import { useAccountSync } from './hooks/useAccountSync.js'
import { useCatalogStatus } from './hooks/useCatalogStatus.js'
import { useLibrary } from './hooks/useLibrary.js'
import { useMovieProfile } from './hooks/useMovieProfile.js'
import { useSearch } from './hooks/useSearch.js'

function App() {
  const library = useLibrary()
  const { watchlist, taste } = library
  const account = useAccountSync(watchlist, library.setWatchlist, taste, library.setTaste)
  const expandedCatalog = useCatalogStatus()
  const search = useSearch({ watchlist, expandedCatalog })
  const profile = useMovieProfile()
  const { loading, response } = search

  function toggleWatchlist(movie) {
    library.toggleWatchlist(movie)
    if (search.isWatchlist) search.keepResultsFocus()
  }

  function findMoreLike(movie) {
    profile.leaveMovie()
    search.searchMoreLike(movie)
  }

  return (
    <main className="app-shell">
      <SiteHeader
        account={account}
        watchlistCount={watchlist.length}
        expandedCatalog={expandedCatalog}
        onShowHomeSections={search.showHomeSections}
        onShowWatchlist={search.showWatchlist}
      />

      <SearchHero
        mode={search.mode}
        query={search.query}
        loading={loading}
        examples={search.examples}
        inputRef={search.refs.searchInput}
        modeButtons={search.refs.modeButtons}
        errorRef={search.refs.errorMessage}
        error={search.error}
        recentSearches={!response && !loading ? search.recentSearches : []}
        taste={taste}
        onQueryChange={search.setQuery}
        onSubmit={search.submitSearch}
        onSelectMode={search.selectMode}
        onModeKeyDown={search.handleModeKeyDown}
        onExample={search.runSearch}
        onReplay={search.replaySearch}
        onForYou={() => search.runForYou(taste)}
        onResetTaste={library.resetTaste}
      />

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
          onDescribeVibe={() => search.chooseMode('vibe')}
          onShowAll={search.showAllResults}
        />
      )}

      {!response && !loading && (
        <>
          <TrendingRow api={API} onOpen={(movie) => profile.openMovie(movie, null, 'Trending on TMDB this week.')} />

          <HomeSections onPick={(prompt) => search.runSearch(prompt, 'vibe')} />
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

      <SiteFooter />
    </main>
  )
}

export default App
