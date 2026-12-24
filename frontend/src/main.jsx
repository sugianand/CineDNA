import React, { useCallback, useState } from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import Intro from './Intro'
import Landing from './Landing'
import './styles.css'
import './hero.css'

const SEEN_KEY = 'cinedna-started'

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
  // landing -> intro (app loads underneath) -> app
  const [stage, setStage] = useState(shouldShowLanding() ? 'landing' : 'app')

  function start() {
    try {
      window.sessionStorage.setItem(SEEN_KEY, '1')
    } catch {
      // Fine: the landing page will just show again next visit.
    }
    window.scrollTo(0, 0)
    setStage('intro')
  }

  const finishIntro = useCallback(() => setStage('app'), [])

  if (stage === 'landing') return <Landing onStart={start} />
  return (
    <>
      <App />
      {stage === 'intro' && <Intro onDone={finishIntro} />}
    </>
  )
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <Root />
  </React.StrictMode>,
)
