import { useEffect, useState } from 'react'
import { parseWatchProviderResponse } from './watchProviders.js'
import './watch-links.css'

const GROUPS = [['stream', 'Stream'], ['free', 'Free'], ['rent', 'Rent'], ['buy', 'Buy']]

function ProviderTile({ provider, link }) {
  const contents = (
    <>
      {provider.logo_url
        ? <img src={provider.logo_url} alt="" width="52" height="52" loading="lazy" />
        : <span className="mp-provider-initial" aria-hidden="true">{provider.name[0]}</span>}
      <span>{provider.name}</span>
    </>
  )
  return link ? (
    <a href={link} target="_blank" rel="noopener noreferrer" className="mp-provider">{contents}</a>
  ) : (
    <span className="mp-provider">{contents}</span>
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
    <section className="mp-section" aria-label="Where to watch">
      <div className="mp-heading">
        <h3>Where to watch</h3>
        <p>
          In the US. Availability data from{' '}
          {data?.link
            ? <a href={data.link} target="_blank" rel="noopener noreferrer">JustWatch via TMDB</a>
            : 'JustWatch via TMDB'}
        </p>
      </div>
      {status === 'loading' && <p className="mp-note">Checking streaming services…</p>}
      {status === 'error' && <p className="mp-note">Couldn’t load streaming info right now.</p>}
      {status === 'done' && data.providers.length === 0 && (
        <p className="mp-note">Not streaming, renting or for sale in the US right now.</p>
      )}
      {status === 'done' && GROUPS.map(([kind, label]) => {
        const providers = data.providers.filter((p) => p.kind === kind)
        if (!providers.length) return null
        return (
          <div className="mp-watch-row" key={kind}>
            <h4>{label}</h4>
            <ul>
              {providers.map((p) => (
                <li key={p.name}>
                  <ProviderTile provider={p} link={p.url ?? data.link} />
                </li>
              ))}
            </ul>
          </div>
        )
      })}
    </section>
  )
}
