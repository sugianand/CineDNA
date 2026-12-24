import {
  TMDB_ATTRIBUTION_NOTICE,
  TMDB_HOME_URL,
  TMDB_LOGO_URL,
} from './tmdbAttribution.js'

/** The end credits, including the attribution TMDB requires. */
export default function SiteFooter() {
  return (
    <footer className="site-footer" aria-label="Credits and site information">
      <p className="site-footer-title">CineDNA</p>
      <p className="site-footer-tagline">Movie discovery by feeling.</p>
      <a
        className="site-footer-link"
        href="https://github.com/sugianand/CineDNA/tree/main/extension"
        target="_blank"
        rel="noreferrer"
      >
        Chrome extension
      </a>
      <section className="tmdb-attribution" aria-label="TMDB data credits">
        <strong>Data credits</strong>
        <a href={TMDB_HOME_URL} target="_blank" rel="noreferrer">
          <img src={TMDB_LOGO_URL} alt="The Movie Database (TMDB)" />
        </a>
        <span>{TMDB_ATTRIBUTION_NOTICE}</span>
      </section>
    </footer>
  )
}
