/**
 * Monochrome 3D exhibition pavilion built with pure CSS 3D transforms.
 * Decorative only — hidden from assistive technology.
 */
export default function Stage() {
  return (
    <div className="scene" aria-hidden="true">
      <div className="beam" style={{ left: "4%" }} />
      <div className="beam" style={{ left: "40%" }} />
      <div className="beam" style={{ left: "74%" }} />

      <div className="floor" />

      <div className="stage">
        <div className="reflection" />
        <div className="platform" />
        <div className="wall" />
        <div className="canopy" />
        <div className="pillar left" />
        <div className="pillar right" />
        <div className="light-post left" />
        <div className="light-post right" />
        <div className="counter" />
      </div>
    </div>
  )
}
