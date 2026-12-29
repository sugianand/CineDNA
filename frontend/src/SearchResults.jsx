import { API } from './api.js'
import FeaturePick from './FeaturePick.jsx'
import { RateButtons, SaveButton } from './MovieActions.jsx'
import { getMovieProfileHref } from './movieLinks.js'
import PosterCard from './PosterCard.jsx'
import {
  EmptyState,
  MoreResults,
  ResultsHeading,
  SearchTicket,
  WatchlistHeading,
} from './ResultsViews.jsx'
import {
  getNextRevealCount,
  getResultsEmptyCopy,
  getResultsLayout,
  getResultsStatus,
  getResultsTitle,
} from './resultsView.js'
import { parseSearchLink } from './searchLinks.js'
import { getIntentHighlights } from './searchRouting.js'
import { getSearchShareUrl } from './shareLinks.js'
import { ratingFor } from './taste.js'
import { isSaved } from './watchlist.js'

/** The ranked matches, title matches or watchlist below the search box. */
export default function SearchResults({
  sectionRef,
  headingRef,
  response,
  batch,
  responseMode,
  isWatchlist,
  visibleLimit,
  watchlist,
  taste,
  onOpen,
  onToggleSave,
  onRate,
  onStartOver,
  onDescribeVibe,
  onShowAll,
}) {
  const { results, intent } = response
  const { showFeature, visibleResults, remaining, shownCount } = getResultsLayout({
    results, responseMode, isWatchlist, visibleLimit,
  })
  const topPick = results[0]
  // Only a search is in the address bar; "For you" picks have no link to share.
  const search = isWatchlist ? null : parseSearchLink(window.location.search)
  const share = search && {
    title: `“${search.query}” on CineDNA`,
    url: getSearchShareUrl(window.location.href, search),
  }

  return (
    <section ref={sectionRef} className="results">
      {isWatchlist ? (
        <WatchlistHeading
          headingRef={headingRef}
          count={results.length}
          note={intent.explanation}
          onStartOver={onStartOver}
        />
      ) : (
        <>
          <SearchTicket
            label={responseMode === 'title' ? 'Title search summary' : 'How we interpreted your search'}
            explanation={intent.explanation}
            highlights={responseMode === 'vibe' ? getIntentHighlights(intent) : []}
          />
          <ResultsHeading
            headingRef={headingRef}
            title={getResultsTitle(results.length, responseMode)}
            status={getResultsStatus({ total: results.length, shownCount, responseMode })}
            share={share}
            onStartOver={onStartOver}
          />
        </>
      )}

      {showFeature && (
        <FeaturePick
          api={API}
          result={topPick}
          saved={isSaved(watchlist, topPick.movie)}
          onOpen={() => onOpen(topPick.movie, topPick.score, topPick.why)}
          onToggleSave={onToggleSave}
        />
      )}

      {results.length > 0 ? (
        <div className="movie-grid">
          {visibleResults.map(({ movie, score, why }, index) => (
            <PosterCard
              key={`${movie.source || 'cinedna'}-${movie.source_id || movie.title}`}
              movie={movie}
              score={score}
              why={why}
              matchLabel={responseMode === 'title' ? 'title match' : 'match'}
              rank={index + (showFeature ? 2 : 1)}
              index={index}
              batch={batch}
              href={getMovieProfileHref(movie, window.location.search)}
              onOpen={() => onOpen(movie, score, why)}
              actions={(
                <>
                  <SaveButton saved={isSaved(watchlist, movie)} movie={movie} onToggle={onToggleSave} />
                  <RateButtons movie={movie} rating={ratingFor(taste, movie)} onRate={onRate} />
                </>
              )}
            />
          ))}
        </div>
      ) : (
        <EmptyState
          {...getResultsEmptyCopy({ isWatchlist, responseMode, intent })}
          onAction={responseMode === 'title' ? onDescribeVibe : onStartOver}
        />
      )}
      {remaining > 0 && (
        <MoreResults
          count={getNextRevealCount(remaining)}
          shown={shownCount}
          total={results.length}
          onShow={onShowAll}
        />
      )}
    </section>
  )
}
