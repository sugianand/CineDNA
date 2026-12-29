import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Clock3, Film, Search, Sparkles, ThumbsDown, ThumbsUp, Wand2 } from 'lucide-react'
import { getRecentSearchKey } from './searchHistory.js'
import { MAX_SEARCH_QUERY_LENGTH } from './searchRouting.js'

const PLACEHOLDER_MS = 3000
const BULB_PITCH = 24

/** Cycles through ideas while the box is empty and unfocused. */
function useRotatingExample(examples, hold) {
  const [index, setIndex] = useState(0)

  useEffect(() => {
    if (hold || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return undefined
    const timer = window.setInterval(() => setIndex((current) => current + 1), PLACEHOLDER_MS)
    return () => window.clearInterval(timer)
  }, [hold])

  return examples[index % examples.length]
}

/** Evenly spaced bulbs around the parent's edge, numbered clockwise for the chase. */
function MarqueeBulbs() {
  const ring = useRef(null)
  const [{ across, down }, setCounts] = useState({ across: 0, down: 0 })

  useLayoutEffect(() => {
    const element = ring.current
    const measure = () => {
      let columns = Math.max(3, Math.round(element.clientWidth / BULB_PITCH))
      const rows = Math.max(3, Math.round(element.clientHeight / BULB_PITCH))
      // The chase lights every third bulb, so the loop needs a multiple of three.
      while ((columns + rows) % 3 !== 0) columns += 1
      setCounts({ across: columns, down: rows })
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  // Hold the chase while the sign is scrolled out of sight.
  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return undefined
    const observer = new IntersectionObserver((entries) => {
      ring.current.toggleAttribute('data-paused', !entries[entries.length - 1].isIntersecting)
    })
    observer.observe(ring.current)
    return () => observer.disconnect()
  }, [])

  const bulbs = []
  const step = (index, count) => `${(index / count) * 100}%`
  for (let i = 0; i < across; i += 1) bulbs.push({ left: step(i, across), top: '0%' })
  for (let i = 0; i < down; i += 1) bulbs.push({ left: '100%', top: step(i, down) })
  for (let i = across; i > 0; i -= 1) bulbs.push({ left: step(i, across), top: '100%' })
  for (let i = down; i > 0; i -= 1) bulbs.push({ left: '0%', top: step(i, down) })

  return (
    <span ref={ring} className="marquee-bulbs" aria-hidden="true">
      {/* Every third bulb shares a group, so the chase only animates three layers' opacity. */}
      {[0, 1, 2].map((group) => (
        <span key={group} className="bulb-group">
          {bulbs.map((position, index) => index % 3 === group && <i key={index} style={position} />)}
        </span>
      ))}
    </span>
  )
}

/** The marquee headline, the search box and the shortcuts underneath it. */
export default function SearchHero({
  mode,
  query,
  loading,
  examples,
  placeholders,
  inputRef,
  modeButtons,
  errorRef,
  error,
  notice,
  recentSearches,
  taste,
  onQueryChange,
  onSubmit,
  onSelectMode,
  onModeKeyDown,
  onExample,
  onReplay,
  onForYou,
  onResetTaste,
}) {
  const [focused, setFocused] = useState(false)
  const example = useRotatingExample(placeholders, focused || query !== '')
  const minLength = mode === 'vibe' ? 3 : 1

  const modeTab = (value, Icon, label) => (
    <button
      id={`search-mode-${value}`}
      ref={(button) => { modeButtons.current[value] = button }}
      type="button"
      role="tab"
      aria-selected={mode === value}
      aria-controls="search-panel"
      tabIndex={mode === value ? 0 : -1}
      className={mode === value ? 'active' : ''}
      onClick={() => onSelectMode(value)}
      onKeyDown={onModeKeyDown}
    >
      <Icon size={15} aria-hidden="true" /> {label}
    </button>
  )

  return (
    <section className="hero">
      <div className="marquee">
        <MarqueeBulbs />
        <h1>What do you feel like watching?</h1>
      </div>
      <p className="hero-lede">Describe a mood, a vibe or a movie you loved. CineDNA reads what you’re after and finds films that feel the same.</p>

      <div className="search-mode-switch" role="tablist" aria-label="Search type">
        {modeTab('vibe', Sparkles, 'Describe a vibe')}
        {modeTab('title', Film, 'Find a movie')}
      </div>

      <div id="search-panel" role="tabpanel" aria-labelledby={`search-mode-${mode}`}>
        <form onSubmit={onSubmit} className="search-box">
          <Search size={22} aria-hidden="true" />
          <input
            ref={inputRef}
            value={query}
            aria-label={mode === 'title' ? 'Search for a movie title' : 'Describe the movie you want'}
            placeholder={`Try: ${example}`}
            onChange={(event) => onQueryChange(event.target.value)}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
            autoComplete="off"
            minLength={minLength}
            maxLength={MAX_SEARCH_QUERY_LENGTH}
          />
          {/* aria-disabled while loading: a disabled button would drop focus. */}
          <button disabled={!loading && query.trim().length < minLength} aria-disabled={loading}>
            {loading ? 'Analyzing…' : mode === 'title' ? 'Search title' : 'Find my movie'}
          </button>
        </form>
      </div>

      <div className="examples" role="group" aria-label="Example searches">
        {examples.map((item) => (
          <button type="button" key={item} onClick={() => onExample(item)}>{item}</button>
        ))}
      </div>

      {recentSearches.length > 0 && (
        <div className="recent-searches">
          <span><Clock3 size={13} aria-hidden="true" /> Recent</span>
          <div>
            {recentSearches.slice(0, 3).map((item) => (
              <button
                type="button"
                key={getRecentSearchKey(item)}
                onClick={() => onReplay(item)}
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
          <ThumbsUp size={14} aria-hidden="true" /> {taste.liked.length} liked · <ThumbsDown size={14} aria-hidden="true" /> {taste.disliked.length} passed
        </span>
        <button
          type="button"
          className="for-you-button"
          disabled={taste.liked.length === 0}
          aria-disabled={loading}
          onClick={onForYou}
          title={taste.liked.length === 0 ? 'Thumbs-up a few movies to unlock picks for you' : 'Recommendations from your ratings'}
        >
          <Wand2 size={15} aria-hidden="true" /> {taste.liked.length === 0 ? 'Like movies to unlock For you' : 'For you'}
        </button>
        {(taste.liked.length > 0 || taste.disliked.length > 0) && (
          <button type="button" className="taste-reset" onClick={onResetTaste}>Reset</button>
        )}
      </div>

      {notice && !error && <p className="search-notice" role="status">{notice}</p>}
      {error && (
        <p ref={errorRef} className="error" role="alert">
          {typeof error === 'string' ? error : error.message}
          {error.link && (
            <>
              {' '}
              <a href={error.link.href} target="_blank" rel="noopener noreferrer">{error.link.label}</a>
            </>
          )}
        </p>
      )}
    </section>
  )
}
