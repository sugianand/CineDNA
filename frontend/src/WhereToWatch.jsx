import { useEffect, useState } from 'react'
import { parseWatchProviderResponse } from './watchProviders.js'

const KIND_LABEL = { stream: 'Stream', free: 'Free', rent: 'Rent', buy: 'Buy' }

function WatchChip({ provider, link }) {
  const contents = (
    <>
      {provider.logo_url && <img src={provider.logo_url} alt="" width="28" height="28" loading="lazy" />}
      <span className="watch-name">{provider.name}</span>
      <span className="watch-kind">{KIND_LABEL[provider.kind]}</span>
    </>
  )
  const className = `watch-chip watch-${provider.kind}`
  return link ? (
    <a href={link} target="_blank" rel="noreferrer" className={className}>{contents}</a>
  ) : (
    <span className={className}>{contents}</span>
  )
}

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
      .then((payload) => {
        const data = parseWatchProviderResponse(payload)
        if (!data) throw new Error('Invalid provider response')
        setState({ status: 'done', data })
      })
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
        <h3>Where to watch</h3>
        <p>In the US, from JustWatch via TMDB</p>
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
              <WatchChip provider={p} link={data.link} />
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
