import { useEffect, useState } from 'react'
import { API } from '../api.js'

/** True once the backend reports that the TMDB catalog is switched on. */
export function useCatalogStatus() {
  const [expandedCatalog, setExpandedCatalog] = useState(false)

  useEffect(() => {
    let cancelled = false

    fetch(`${API}/api/health`)
      .then((res) => (res.ok ? res.json() : null))
      .then((body) => {
        if (!cancelled) setExpandedCatalog(Boolean(body?.tmdb_enabled))
      })
      .catch(() => {
        if (!cancelled) setExpandedCatalog(false)
      })

    return () => {
      cancelled = true
    }
  }, [])

  return expandedCatalog
}
