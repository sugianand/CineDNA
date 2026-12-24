import { useEffect, useState } from 'react'

const STEPS = [
  'Reading what you asked for…',
  'Pulling candidates from thousands of movies…',
  'Checking each plot against your words…',
  'Lining up your best matches…',
]

/**
 * Loading message that walks through what the search is doing, beside a film
 * leader that counts down as the steps go by.
 */
export default function LoadingSteps() {
  const [step, setStep] = useState(0)
  useEffect(() => {
    const timer = window.setInterval(() => setStep((s) => Math.min(s + 1, STEPS.length - 1)), 1800)
    return () => window.clearInterval(timer)
  }, [])
  return (
    <div className="loading-banner" role="status">
      <svg className="leader" viewBox="0 0 100 100" aria-hidden="true" focusable="false">
        <circle className="leader-face" cx="50" cy="50" r="48" />
        <g className="leader-sweep">
          <path d="M50 50V2A48 48 0 0 0 8.4 26Z" />
          <line x1="50" y1="50" x2="50" y2="2" />
        </g>
        <path className="leader-rule" d="M50 2V98M2 50H98" />
        <circle className="leader-ring" cx="50" cy="50" r="39" />
        <circle className="leader-ring" cx="50" cy="50" r="31" />
        <text x="50" y="52">{STEPS.length - step}</text>
      </svg>
      <strong key={step}>{STEPS[step]}</strong>
    </div>
  )
}
