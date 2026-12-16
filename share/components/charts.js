function formatTick(value) {
  const digits = Math.abs(value) >= 100 || Number.isInteger(value) ? 0 : 1
  return new Intl.NumberFormat("en-IE", { maximumFractionDigits: digits }).format(value)
}

function segments(points) {
  const runs = []
  let current = []
  for (const point of points) {
    if (point.value === null || Number.isNaN(point.value)) {
      if (current.length) runs.push(current)
      current = []
    } else {
      current.push(point)
    }
  }
  if (current.length) runs.push(current)
  return runs
}

export function LineChart({ panel }) {
  const width = 800
  const height = 340
  const left = 64
  const right = 36
  const top = 16
  const bottom = 36
  const plotWidth = width - left - right
  const plotHeight = height - top - bottom
  const values = panel.series.flatMap((series) =>
    series.points.map((point) => point.value).filter((value) => value !== null && !Number.isNaN(value)),
  )
  if (!values.length) return null

  let min = Math.min(...values)
  let max = Math.max(...values)
  if (min === max) {
    min -= 1
    max += 1
  }
  const pad = (max - min) * 0.08
  min -= pad
  max += pad

  const xOf = (minutes) => left + (minutes / 1440) * plotWidth
  const yOf = (value) => top + ((max - value) / (max - min)) * plotHeight
  const yTicks = Array.from({ length: 5 }, (_, index) => min + ((max - min) * index) / 4)
  const hours = [0, 6, 12, 18, 24]

  return (
    <figure className="chart-scroll">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${panel.title} in ${panel.unit}`}>
        {yTicks.map((tick) => (
          <g key={tick}>
            <line x1={left} x2={width - right} y1={yOf(tick)} y2={yOf(tick)} className="grid" />
            <text x={left - 8} y={yOf(tick) + 4} textAnchor="end" className="tick">
              {formatTick(tick)}
            </text>
          </g>
        ))}
        {min < 0 && max > 0 ? (
          <line x1={left} x2={width - right} y1={yOf(0)} y2={yOf(0)} className="zero" />
        ) : null}
        {panel.series.map((series) =>
          segments(series.points).map((run, index) =>
            run.length === 1 ? (
              <circle
                key={`${series.key}-${index}`}
                cx={xOf(run[0].minutes)}
                cy={yOf(run[0].value)}
                r="3"
                fill={series.color}
              />
            ) : (
              <polyline
                key={`${series.key}-${index}`}
                fill="none"
                stroke={series.color}
                strokeWidth="2"
                strokeLinejoin="round"
                strokeLinecap="round"
                strokeDasharray={series.kind === "forecast" ? "6 4" : undefined}
                points={run.map((point) => `${xOf(point.minutes)},${yOf(point.value)}`).join(" ")}
              />
            ),
          ),
        )}
        {hours.map((hour) => {
          const anchor = hour === 0 ? "start" : hour === 24 ? "end" : "middle"
          const x = hour === 0 ? left : hour === 24 ? width - right : xOf(hour * 60)
          return (
            <text key={hour} x={x} y={height - 10} textAnchor={anchor} className="tick">
              {`${String(hour).padStart(2, "0")}:00`}
            </text>
          )
        })}
      </svg>
      <figcaption>
        <ul className="legend">
          {panel.series.map((series) => (
            <li key={series.key}>
              <span
                className="swatch"
                style={{
                  background:
                    series.kind === "forecast"
                      ? `repeating-linear-gradient(90deg, ${series.color} 0 5px, transparent 5px 8px)`
                      : series.color,
                }}
              />
              {series.label} ({series.kind})
            </li>
          ))}
        </ul>
      </figcaption>
    </figure>
  )
}

export function formatReading(value, unit) {
  if (value === null || Number.isNaN(value)) return "—"
  const digits = Math.abs(value) >= 100 ? 0 : 1
  const text = new Intl.NumberFormat("en-IE", {
    minimumFractionDigits: 0,
    maximumFractionDigits: digits,
  }).format(value)
  return `${text} ${unit}`
}
