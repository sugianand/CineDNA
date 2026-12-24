import { useEffect, useRef } from 'react'
import { introPixelRatio } from './introSettings.js'
import Logo from './Logo.jsx'

const DURATION = 2400
const AMBER = [255, 200, 92]
const VELVET = [214, 72, 120]
const SCREEN = [238, 234, 247]
const POINTS = 170 // per strand
const RUNG_EVERY = 6 // a film-frame rung every N points

const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v))
const span = (t, a, b) => clamp((t - a) / (b - a))
const easeInOut = (x) => (x < 0.5 ? 4 * x * x * x : 1 - (-2 * x + 2) ** 3 / 2)
const easeIn = (x) => x * x * x
const easeOut = (x) => 1 - (1 - x) ** 3
const rgba = ([r, g, b], a) => `rgba(${r},${g},${b},${a})`

/**
 * Opening transition after "Start finding movies".
 * 1. The logo unfolds into a 3D double helix at the same spot.
 * 2. The helix stretches across the screen and turns horizontal while it spins;
 *    a scan beam sweeps left to right, lighting the film-frame rungs.
 * 3. The camera dives in, points streak, and an aperture ring opens from the
 *    centre to reveal the app underneath.
 */
export default function Intro({ onDone }) {
  const rootRef = useRef(null)
  const canvasRef = useRef(null)
  const crispRef = useRef(null)
  const logoRef = useRef(null)

  useEffect(() => {
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    if (reduce) {
      onDone()
      return undefined
    }
    const root = rootRef.current
    const canvas = canvasRef.current
    const logo = logoRef.current
    const trailCtx = canvas.getContext('2d')
    const crisp = crispRef.current
    const crispCtx = crisp.getContext('2d')
    let width = 0
    let height = 0
    let dpr = 1
    let frame = 0
    let finished = false

    function resize() {
      dpr = introPixelRatio(window.devicePixelRatio, window.matchMedia('(max-width: 760px)').matches)
      width = window.innerWidth
      height = window.innerHeight
      for (const [c, cx2] of [[canvas, trailCtx], [crisp, crispCtx]]) {
        c.width = Math.round(width * dpr)
        c.height = Math.round(height * dpr)
        cx2.setTransform(dpr, 0, 0, dpr, 0, 0)
      }
    }
    resize()
    window.addEventListener('resize', resize)

    const start = performance.now()

    function draw(now) {
      const t = clamp((now - start) / DURATION)
      const cx = width / 2
      const cy = height / 2
      const diag = Math.hypot(width, height)

      // Phases
      const unfold = easeOut(span(t, 0.06, 0.3)) // logo -> helix
      const stretch = easeInOut(span(t, 0.12, 0.52)) // grows + turns horizontal
      const scan = span(t, 0.3, 0.72) // beam position 0..1
      const dive = easeIn(span(t, 0.56, 1)) // camera flies in
      const reveal = easeInOut(span(t, 0.66, 0.98)) // aperture opens

      // Trails: translucent fill instead of a clear gives motion streaks that
      // lengthen as the camera speeds up.
      let ctx = trailCtx
      ctx.globalCompositeOperation = 'source-over'
      ctx.fillStyle = `rgba(13, 9, 24, ${0.55 - 0.35 * dive})`
      ctx.fillRect(0, 0, width, height)
      // Rungs, scan beam and aperture ring are redrawn sharp every frame.
      crispCtx.clearRect(0, 0, width, height)

      // Logo hands over to the helix.
      logo.style.opacity = String(1 - unfold)
      logo.style.transform = `translate(-50%, -50%) scale(${1 + 0.25 * unfold}) rotate(${-90 * stretch}deg)`

      // Grow mostly after the turn, so the helix never sweeps off-screen mid-rotation.
      const length = 120 + (Math.max(width, 900) * 1.15 - 120) * stretch ** 2.2 // axis length
      const radius = (26 + Math.min(height * 0.17, 150) * stretch) * (0.6 + 0.4 * unfold)
      const axisAngle = (Math.PI / 2) * (1 - stretch) // vertical -> horizontal
      const spin = now / 1000 * 2.2 + stretch * 3
      const turns = 1.3 + 2.4 * stretch
      const zoom = 1 + 11 * dive
      const focal = 620
      const ax = Math.cos(axisAngle)
      const ay = Math.sin(axisAngle)
      const nx = -ay
      const ny = ax

      const project = (u, phase) => {
        // u in [-0.5, 0.5] along the axis
        const theta = u * turns * Math.PI * 2 + spin + phase
        const along = u * length
        const across = Math.cos(theta) * radius
        const depth = Math.sin(theta) * radius
        const scale = focal / (focal - depth)
        const x = cx + (along * ax + across * nx) * scale * zoom
        const y = cy + (along * ay + across * ny) * scale * zoom
        return { x, y, depth, scale: scale * zoom, front: (depth / radius + 1) / 2 }
      }

      const alpha = unfold * (1 - span(t, 0.9, 1))
      ctx = crispCtx
      ctx.globalCompositeOperation = 'lighter'

      // Rungs (film frames) first, so strand points sit on top.
      for (let i = 0; i <= POINTS; i += RUNG_EVERY) {
        const u = i / POINTS - 0.5
        const a = project(u, 0)
        const b = project(u, Math.PI)
        const pos = i / POINTS
        const lit = Math.exp(-(((pos - scan) / 0.07) ** 2)) * (scan > 0 && scan < 1 ? 1 : 0)
        const base = 0.1 + 0.25 * span(scan, pos - 0.02, pos + 0.02) // stays faintly lit once scanned
        // A rung pointing at the camera collapses to a sliver; fade it out
        // instead of drawing a spinning rectangle.
        const span2d = Math.hypot(b.x - a.x, b.y - a.y)
        const facing = clamp((span2d / (2 * radius * zoom) - 0.35) / 0.45)
        const glow = (base + 0.9 * lit) * alpha * facing * facing
        if (glow < 0.02) continue
        const mx = (a.x + b.x) / 2
        const my = (a.y + b.y) / 2
        const len = span2d * 0.72
        // Keep every frame square to the axis so rungs read as a neat film strip.
        const ang = axisAngle + Math.PI / 2
        const w = 7 * ((a.scale + b.scale) / 2)
        ctx.save()
        ctx.translate(mx, my)
        ctx.rotate(ang)
        ctx.strokeStyle = rgba(SCREEN, glow)
        ctx.lineWidth = 1.2 + lit * 1.4
        ctx.strokeRect(-len / 2, -w / 2, len, w)
        if (lit > 0.4) {
          ctx.fillStyle = rgba(AMBER, 0.18 * lit * alpha)
          ctx.fillRect(-len / 2, -w / 2, len, w)
        }
        ctx.restore()
      }

      // Strands as glowing point chains, depth-shaded (on the trail layer).
      ctx = trailCtx
      ctx.globalCompositeOperation = 'lighter'
      for (const [phase, color] of [[0, AMBER], [Math.PI, VELVET]]) {
        for (let i = 0; i <= POINTS; i++) {
          const u = i / POINTS - 0.5
          const p = project(u, phase)
          const pos = i / POINTS
          const lit = Math.exp(-(((pos - scan) / 0.05) ** 2))
          const size = (1.1 + 2.6 * p.front) * Math.min(p.scale, 6)
          const a = (0.25 + 0.75 * p.front) * alpha
          ctx.fillStyle = rgba(color, a)
          ctx.beginPath()
          ctx.arc(p.x, p.y, size, 0, Math.PI * 2)
          ctx.fill()
          if (p.front > 0.55 || lit > 0.3) {
            ctx.fillStyle = rgba(color, (0.08 + 0.25 * lit) * alpha)
            ctx.beginPath()
            ctx.arc(p.x, p.y, size * 4, 0, Math.PI * 2)
            ctx.fill()
          }
        }
      }

      // Scan beam: a soft vertical light following the scan position.
      ctx = crispCtx
      if (scan > 0 && scan < 1 && alpha > 0) {
        const bx = cx + (scan - 0.5) * length * ax * zoom
        const g = ctx.createLinearGradient(bx - 80, 0, bx + 80, 0)
        g.addColorStop(0, 'rgba(255,200,92,0)')
        g.addColorStop(0.5, rgba(AMBER, 0.12 * alpha * stretch))
        g.addColorStop(1, 'rgba(255,200,92,0)')
        ctx.fillStyle = g
        ctx.fillRect(bx - 80, 0, 160, height)
      }

      // Aperture: the hole that reveals the app, with a crisp ring at its edge.
      const hole = reveal * diag * 0.6
      root.style.setProperty('--hole', `${hole}px`)
      if (reveal > 0 && reveal < 1) {
        ctx.globalCompositeOperation = 'source-over'
        ctx.strokeStyle = rgba(AMBER, 0.9 * (1 - reveal))
        ctx.lineWidth = 2 + 6 * (1 - reveal)
        ctx.beginPath()
        ctx.arc(cx, cy, hole + 3, 0, Math.PI * 2)
        ctx.stroke()
        ctx.strokeStyle = rgba(SCREEN, 0.35 * (1 - reveal))
        ctx.lineWidth = 1
        ctx.beginPath()
        ctx.arc(cx, cy, hole + 14, 0, Math.PI * 2)
        ctx.stroke()
      }

      if (t < 1) {
        frame = requestAnimationFrame(draw)
      } else if (!finished) {
        finished = true
        onDone()
      }
    }

    frame = requestAnimationFrame(draw)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('resize', resize)
    }
  }, [onDone])

  return (
    <div className="intro" ref={rootRef} aria-hidden="true">
      <canvas ref={canvasRef} />
      <canvas ref={crispRef} />
      <div className="intro-logo" ref={logoRef}><Logo size={120} className="intro-logo-mark" /></div>
    </div>
  )
}
