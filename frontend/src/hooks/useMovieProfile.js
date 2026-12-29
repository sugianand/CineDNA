import { useEffect, useRef, useState } from 'react'
import { API } from '../api.js'
import { focusFirstDialogControl, restoreDialogFocus } from '../dialogFocus.js'
import { useMovieDetails } from '../MovieDetails.jsx'
import {
  getMovieLookupQuery,
  getMovieProfileExitHref,
  getMovieProfileHref,
  parseMovieProfileLink,
} from '../movieLinks.js'
import { getCloseSteps, getStoredMovie, movieHistoryState } from '../movieHistory.js'
import { createRequestTracker } from '../requestTracker.js'
import { canStepBackFromProfile } from '../viewNavigation.js'

/**
 * The movie dialog: which movie is open, how that is mirrored in the ?movie=
 * URL and browser history, and where focus goes when it opens and closes.
 */
export function useMovieProfile(onFocusLost) {
  const [selected, setSelected] = useState(null)
  const details = useMovieDetails(API, selected?.movie ?? null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const profileRequests = useRef(null)
  const panelRef = useRef(null)
  const returnFocusTarget = useRef(null)
  const openedFromLink = useRef(false)
  const movingOn = useRef(false)

  if (profileRequests.current === null) {
    profileRequests.current = createRequestTracker()
  }

  const isOpen = Boolean(selected || loading || error)
  const view = selected
    ? 'profile'
    : loading
      ? 'loading'
      : error
        ? 'error'
        : 'closed'

  useEffect(() => {
    if (!isOpen) return undefined

    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const returnFocus = returnFocusTarget.current

    return () => {
      document.body.style.overflow = previousOverflow
      returnFocusTarget.current = null
      const fromLink = openedFromLink.current
      openedFromLink.current = false
      // A new search takes focus to its results instead.
      if (movingOn.current) {
        movingOn.current = false
        return
      }
      requestAnimationFrame(() => {
        if (restoreDialogFocus(returnFocus)) return
        // The opener has gone, or the movie came from a link and never had one.
        if (returnFocus || fromLink) onFocusLost?.()
      })
    }
  }, [isOpen])

  useEffect(() => {
    if (view === 'closed') return undefined

    const focusFrame = requestAnimationFrame(() => {
      focusFirstDialogControl(panelRef.current)
    })
    return () => cancelAnimationFrame(focusFrame)
  }, [view])

  // Opens the movie named in the URL, on first load and on Back or Forward.
  useEffect(() => {
    let active = true
    const requestTracker = profileRequests.current

    async function restoreMovieLink() {
      requestTracker.cancel()
      const link = parseMovieProfileLink(window.location.search)
      if (!link) {
        setSelected(null)
        setLoading(false)
        setError('')
        return
      }
      rememberFocus()
      const stored = getStoredMovie(window.history.state, window.location.search)
      if (stored) {
        setSelected(stored)
        setLoading(false)
        setError('')
        return
      }
      const controller = requestTracker.start()
      openedFromLink.current = true
      setLoading(true)
      setError('')
      try {
        const res = await fetch(`${API}/api/movie?${getMovieLookupQuery(link)}`, { signal: controller.signal })
        if (!res.ok) throw new Error('Movie not found')
        const movie = await res.json()
        if (active && requestTracker.isActive(controller)) {
          setSelected({ movie, score: null, why: 'Movie DNA profile' })
        }
      } catch (lookupError) {
        if (lookupError.name !== 'AbortError' && active && requestTracker.isActive(controller)) {
          setSelected(null)
          setError('Could not load this movie. Try searching for its title again.')
        }
      } finally {
        if (active && requestTracker.isActive(controller)) {
          requestTracker.finish(controller)
          setLoading(false)
        }
      }
    }

    window.addEventListener('popstate', restoreMovieLink)
    restoreMovieLink()
    return () => {
      active = false
      requestTracker.cancel()
      window.removeEventListener('popstate', restoreMovieLink)
    }
  }, [])

  // While the dialog is already up, focus is inside it, so keep the older target.
  function rememberFocus() {
    if (panelRef.current) return
    const focused = document.activeElement
    if (focused && focused !== document.body) returnFocusTarget.current = focused
  }

  function openMovie(movie, score, why) {
    rememberFocus()
    openedFromLink.current = false
    profileRequests.current.cancel()
    const target = getMovieProfileHref(movie, window.location.search)
    const state = movieHistoryState(window.history.state, window.location.search, { movie, score, why })
    window.history.pushState(state, '', target)
    setError('')
    setLoading(false)
    setSelected({ movie, score, why })
  }

  function closeMovie() {
    profileRequests.current.cancel()
    const steps = getCloseSteps(window.history.state)
    if (steps) {
      // Leave no extra entries behind, so the next Back press does something.
      window.history.go(-steps)
    } else {
      window.history.replaceState(null, '', getMovieProfileExitHref(window.location.href))
    }
    setSelected(null)
    setError('')
    setLoading(false)
  }

  /** Drops the open movie without stepping back, for moving on to a new search. */
  function leaveMovie() {
    // The entry this dialog added is now a copy of the page under it.
    const spareEntry = canStepBackFromProfile(window.history.state)
    movingOn.current = true
    window.history.replaceState(null, '', getMovieProfileExitHref(window.location.href))
    setSelected(null)
    return spareEntry
  }

  return { selected, details, loading, error, panelRef, openMovie, closeMovie, leaveMovie }
}
