import { useEffect, useState } from 'react'

const STEPS = [
  'Reading what you asked for…',
  'Pulling candidates from thousands of movies…',
  'Checking each plot against your words…',
  'Lining up your best matches…',
]

/** Loading message that walks through what the search is doing, with a bar that keeps count. */
export default function LoadingSteps() {
  const [step, setStep] = useState(0)
  useEffect(() => {
    const timer = window.setInterval(() => setStep((s) => Math.min(s + 1, STEPS.length - 1)), 1800)
    return () => window.clearInterval(timer)
  }, [])
  return (
    <div className="loading-banner" role="status">
      <strong>{STEPS[step]}</strong>
      <span className="loading-track" aria-hidden="true">
        {STEPS.map((label, index) => <i key={label} className={index <= step ? 'done' : undefined} />)}
      </span>
    </div>
  )
}
