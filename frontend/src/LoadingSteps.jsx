import { useEffect, useState } from 'react'
import { Clapperboard } from 'lucide-react'

const STEPS = [
  'Reading what you asked for…',
  'Pulling candidates from thousands of movies…',
  'Checking each plot against your words…',
  'Lining up your best matches…',
]

/** Loading message that walks through what the search is doing. */
export default function LoadingSteps() {
  const [step, setStep] = useState(0)
  useEffect(() => {
    const timer = window.setInterval(() => setStep((s) => Math.min(s + 1, STEPS.length - 1)), 1800)
    return () => window.clearInterval(timer)
  }, [])
  return (
    <div className="loading-banner" role="status">
      <Clapperboard size={20} aria-hidden="true" />
      <div>
        <strong key={step}>{STEPS[step]}</strong>
        <span className="loading-progress" aria-hidden="true">
          {STEPS.map((_, i) => <i key={i} className={i <= step ? 'on' : ''} />)}
        </span>
      </div>
    </div>
  )
}
