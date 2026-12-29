/** Base URL of the backend. Empty when the frontend and API share an origin. */
export const API = import.meta.env.VITE_API_URL || ''

/** The public site, for builds that cannot reach the API themselves. */
export const LIVE_SITE = 'https://cinedna-hpji.onrender.com'

/**
 * True for a build made to be viewed inside a sandboxed preview (such as a
 * Claude artifact), where the browser blocks every request to another site.
 */
export const PREVIEW_ONLY = import.meta.env.VITE_PREVIEW_ONLY === '1'

export { fetchWithRetry, RETRY_DELAYS_MS } from './fetchWithRetry.js'
