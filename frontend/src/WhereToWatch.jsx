import { useEffect, useState } from 'react'

const KIND_LABEL = { stream: 'Stream', free: 'Free', rent: 'Rent', buy: 'Buy' }

export default function WhereToWatch({ api, movie }) {
  const [state, setState] = useState({ status: 'loading', data: null })

  useEffect(() => {
    const controller = new AbortController()
    const params = new URLSearchParams({ title: movie.title, region: 'US' })
    if (movie.year) params.set('year', String(movie.year))
    if (movie.source === 'tmdb' && movie.source_id) params.set('source_id', movie.source_id)
    setState({ status: 'loading', data: null })
    fetch(`${api}/api/providers?${params}`, { signal: controller.signal })
      .then((res) => (res.ok ? res.json() : Promise.reject(res)))
      .then((data) => setState({ status: 'done', data }))
      .catch((error) => {
        if (error?.name !== 'AbortError') setState({ status: 'error', data: null })
      })
    return () => controller.abort()
  }, [api, movie.title, movie.year, movie.source, movie.source_id])

  const { status, data } = state
  if (status === 'done' && data && data.available === false) return null

  return (
    <section className="watch-section" aria-label="Where to watch">
      <div className="dna-section-heading">
        <span>WHERE TO WATCH</span>
        <p>United States · data from JustWatch via TMDB</p>
      </div>
      {status === 'loading' && <p className="watch-note">Checking streaming services…</p>}
      {status === 'error' && <p className="watch-note">Couldn’t load streaming info right now.</p>}
      {status === 'done' && data.providers.length === 0 && (
        <p className="watch-note">Not streaming, renting or for sale in the US right now.</p>
      )}
      {status === 'done' && data.providers.length > 0 && (
        <ul className="watch-list">
          {data.providers.map((p) => (
            <li key={p.name}>
              <a href={data.link || '#'} target="_blank" rel="noreferrer" className={`watch-chip watch-${p.kind}`}>
                {p.logo_url && <img src={p.logo_url} alt="" width="28" height="28" loading="lazy" />}
                <span className="watch-name">{p.name}</span>
                <span className="watch-kind">{KIND_LABEL[p.kind]}</span>
              </a>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
