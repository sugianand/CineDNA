import { EXAMPLE_SEARCHES, STEPS } from './landingContent.js'
import { TMDB_ATTRIBUTION_NOTICE, TMDB_HOME_URL } from './tmdbAttribution.js'

/** A stand-in result card. Only the poster and title are real; the rest says what goes there. */
function ExampleResult({ movie }) {
  return (
    <figure className="landing-result">
      <div className="landing-result-card">
        <div className="landing-result-poster">
          {movie && <img src={movie.poster_url} alt="" loading="lazy" onError={(e) => { e.currentTarget.hidden = true }} />}
        </div>
        <div className="landing-result-body">
          <p className="landing-result-title">{movie?.title ?? 'Movie title'}</p>
          <p className="landing-result-year">{movie?.year ?? 'Year'}</p>
          <p className="landing-result-match"><strong>92%</strong> match</p>
          <p>Why it fits: one sentence tying the film to what you asked for.</p>
          <ul aria-label="Links on a result">
            <li>Trailer</li>
            <li>Stream on …</li>
            <li>Rent on …</li>
          </ul>
        </div>
      </div>
      <figcaption>An example. Your score, reason and streaming services will differ.</figcaption>
    </figure>
  )
}

/** Everything below the first screen, for people who want to know more before starting. */
export default function LandingDetails({ movie, onSearch }) {
  return (
    <div className="landing-details">
      <section id="landing-how" aria-labelledby="landing-how-title">
        <h2 id="landing-how-title" tabIndex={-1}>How it works</h2>
        <ol className="landing-steps">
          {STEPS.map(({ title, text }) => (
            <li key={title}>
              <h3>{title}</h3>
              <p>{text}</p>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="landing-try-title">
        <h2 id="landing-try-title">Try one</h2>
        <p>Choose a search and see what comes back.</p>
        <ul className="landing-examples">
          {EXAMPLE_SEARCHES.map((query) => (
            <li key={query}>
              <button type="button" onClick={() => onSearch(query)}>{query}</button>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="landing-result-title">
        <h2 id="landing-result-title">What you get</h2>
        <ExampleResult movie={movie} />
      </section>

      <div className="landing-extras">
        <p>No account needed. Sign in only if you want your watchlist on every device.</p>
        <p>
          There is also a{' '}
          <a href="https://github.com/sugianand/CineDNA/tree/main/extension" target="_blank" rel="noreferrer">
            CineDNA Chrome extension
          </a>.
        </p>
      </div>

      <footer className="landing-footer">
        Movie data and images from <a href={TMDB_HOME_URL} target="_blank" rel="noreferrer">TMDB</a>.
        {' '}{TMDB_ATTRIBUTION_NOTICE}
      </footer>
    </div>
  )
}
