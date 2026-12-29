import React, { startTransition, useCallback, useEffect, useState } from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import Intro from './Intro'
import Landing from './Landing'
import './styles.css'
import './hero.css'

const SEEN_KEY = 'cinedna-started'
// Mounting the app is heavy, so it waits until the intro is under way.
const APP_MOUNT_DELAY_MS = 300

function shouldShowLanding() {
  // Deep links (a shared movie or search) skip straight into the app, and so
  // does a sign-in link coming back from Google or an email, so the app can
  // finish signing in. Supabase puts its tokens or an error in the URL hash.
  if (window.location.search) return false
  if (/(^|[#&])(access_token|error_description)=/.test(window.location.hash)) return false
  try {
    return window.sessionStorage.getItem(SEEN_KEY) !== '1'
  } catch {
    return true
  }
}

function Root() {
  // landing -> intro (app loads underneath, inert) -> app
  const [stage, setStage] = useState(shouldShowLanding() ? 'landing' : 'app')

  const [appReady, setAppReady] = useState(false)
  const [cameFromLanding, setCameFromLanding] = useState(false)

  useEffect(() => {
    if (stage !== 'intro') return undefined
    const timer = window.setTimeout(
      () => startTransition(() => setAppReady(true)),
      APP_MOUNT_DELAY_MS,
    )
    return () => window.clearTimeout(timer)
  }, [stage])

  function start() {
    try {
      window.sessionStorage.setItem(SEEN_KEY, '1')
    } catch {
      // Fine: the landing page will just show again next visit.
    }
    // Instant: the page may be scrolled well down, and the app does its own scrolling.
    window.scrollTo({ top: 0, behavior: 'instant' })
    setCameFromLanding(true)
    setStage('intro')
  }

  const finishIntro = useCallback(() => setStage('app'), [])

  if (stage === 'landing') return <Landing onStart={start} />
  return (
    <>
      {(stage === 'app' || appReady) && (
        <App inert={stage === 'intro'} focusOnReady={cameFromLanding && stage === 'app'} />
      )}
      {stage === 'intro' && <Intro onDone={finishIntro} />}
    </>
  )
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <Root />
  </React.StrictMode>,
)
