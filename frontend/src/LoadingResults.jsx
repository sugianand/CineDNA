import LoadingSteps from './LoadingSteps.jsx'

/** Progress steps and placeholder cards shown while a request is in flight. */
export default function LoadingResults({ sectionRef }) {
  return (
    <section ref={sectionRef} className="results" aria-live="polite" aria-busy="true">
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
  )
}
