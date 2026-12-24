import { Bookmark } from 'lucide-react'
import AccountMenu from './AccountMenu.jsx'
import Logo from './Logo.jsx'
import { getAppHomeHref } from './movieLinks.js'

export default function SiteHeader({
  account, watchlistCount, expandedCatalog, onShowHomeSections, onShowWatchlist,
}) {
  return (
    <header className="site-header">
      <a
        className="brand"
        href={getAppHomeHref(window.location.href)}
        aria-label="CineDNA home"
      >
        <Logo size={36} />
        <span>CineDNA</span>
      </a>
      <nav className="top-nav" aria-label="Primary navigation">
        <a href="#discover" onClick={onShowHomeSections}>Discover</a>
        <a href="#how-it-works" onClick={onShowHomeSections}>How it works</a>
      </nav>
      <button type="button" className="watchlist-link" onClick={onShowWatchlist}>
        <Bookmark size={16} /> Watchlist{watchlistCount > 0 ? ` (${watchlistCount})` : ''}
      </button>
      {account.client && <AccountMenu {...account} />}
      <span className="catalog-pill">
        <span className={`catalog-dot ${expandedCatalog ? 'catalog-dot-live' : ''}`} />
        {expandedCatalog ? 'Expanded catalog live' : 'CineDNA catalog'}
      </span>
    </header>
  )
}
