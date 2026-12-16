const CHART = "https://www.smartgriddashboard.com/api/chart/"
const INTERCONN = "https://www.interconn.smartgriddashboard.com/api/Interconnector"

const MONTHS = {
  Jan: 1,
  Feb: 2,
  Mar: 3,
  Apr: 4,
  May: 5,
  Jun: 6,
  Jul: 7,
  Aug: 8,
  Sep: 9,
  Oct: 10,
  Nov: 11,
  Dec: 12,
}

const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

export const SERIES = [
  { key: "WIND_ACTUAL", label: "Wind actual", kind: "measured", unit: "MW", color: "#2c7fb8", panel: "power" },
  { key: "WIND_FCAST", label: "Wind forecast", kind: "forecast", unit: "MW", color: "#1a6b5c", panel: "power" },
  { key: "SOLAR_ACTUAL", label: "Solar actual", kind: "measured", unit: "MW", color: "#e07a1f", panel: "power" },
  { key: "SOLAR_FCAST", label: "Solar forecast", kind: "forecast", unit: "MW", color: "#c4a15a", panel: "power" },
  { key: "SYSTEM_DEMAND", label: "Demand", kind: "measured", unit: "MW", color: "#1a1814", panel: "power" },
  { key: "CO2_INTENSITY", label: "CO2 intensity", kind: "measured", unit: "g/kWh", color: "#b4332a", panel: "intensity" },
  { key: "CO2_EMISSIONS", label: "CO2 emissions", kind: "measured", unit: "t/h", color: "#b4332a", panel: "emissions" },
  { key: "INTER_EWIC", label: "EWIC", kind: "measured", unit: "MW", color: "#6a3d9a", panel: "links" },
  { key: "INTER_GRNLK", label: "Greenlink", kind: "measured", unit: "MW", color: "#2d7a32", panel: "links" },
  { key: "INTER_MOYLE", label: "Moyle", kind: "measured", unit: "MW", color: "#1f6f8b", panel: "links" },
  { key: "INTER_NET", label: "Interconnector net", kind: "measured", unit: "MW", color: "#1a1814", panel: "links" },
]

const PANELS = [
  {
    id: "power",
    title: "Generation and demand",
    unit: "MW",
    keys: ["WIND_ACTUAL", "WIND_FCAST", "SOLAR_ACTUAL", "SOLAR_FCAST", "SYSTEM_DEMAND"],
  },
  { id: "intensity", title: "CO2 intensity", unit: "g/kWh", keys: ["CO2_INTENSITY"] },
  { id: "emissions", title: "CO2 emissions", unit: "t/h", keys: ["CO2_EMISSIONS"] },
  {
    id: "links",
    title: "Interconnectors",
    unit: "MW",
    keys: ["INTER_EWIC", "INTER_GRNLK", "INTER_MOYLE", "INTER_NET"],
  },
]

const HEADLINES = ["SYSTEM_DEMAND", "WIND_ACTUAL", "SOLAR_ACTUAL", "CO2_INTENSITY"]

const byKey = new Map(SERIES.map((series) => [series.key, series]))

export function dublinStamp(now = new Date()) {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-GB", {
      timeZone: "Europe/Dublin",
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    })
      .formatToParts(now)
      .filter((part) => part.type !== "literal")
      .map((part) => [part.type, part.value]),
  )
  const monthName = MONTH_NAMES[Number(parts.month) - 1]
  const display = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Dublin",
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(now)
  return {
    iso: `${parts.year}-${parts.month}-${parts.day}`,
    chart: `${parts.day}-${monthName}-${parts.year}`,
    start: `${parts.year}${parts.month}${parts.day}0000`,
    end: `${parts.year}${parts.month}${parts.day}2359`,
    display,
  }
}

export function dublinClock(now = new Date()) {
  const clock = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Dublin",
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).format(now)
  return `${clock} Dublin`
}

function parseClock(text, monthMap) {
  if (typeof text !== "string" || !text.includes(" ")) return null
  const [dayText, timeText] = text.split(" ")
  const [day, month, year] = dayText.split("-")
  const [hour, minute, second] = (timeText || "").split(":")
  const monthNumber = monthMap(month)
  if (!monthNumber || [day, year, hour, minute, second].some((part) => part === undefined || part === "")) {
    return null
  }
  return {
    minutes: Number(hour) * 60 + Number(minute) + Number(second) / 60,
    label: `${hour.padStart(2, "0")}:${minute.padStart(2, "0")}`,
  }
}

function parseChartTime(text) {
  return parseClock(text, (month) => MONTHS[month])
}

function parseInterTime(text) {
  return parseClock(text, (month) => {
    const number = Number(month)
    return number >= 1 && number <= 12 ? number : null
  })
}

function pivot(rows, keys, timeKey, fieldKey, parse) {
  const allowed = new Set(keys)
  const byStamp = new Map()
  for (const row of rows) {
    const stamp = row?.[timeKey]
    const field = row?.[fieldKey]
    if (!stamp || !allowed.has(field)) continue
    const when = parse(String(stamp))
    if (!when || Number.isNaN(when.minutes)) continue
    const slot = byStamp.get(String(stamp)) ?? { ...when, values: {} }
    const raw = row.Value
    slot.values[field] = raw === null || raw === undefined || raw === "" ? null : Number(raw)
    if (Number.isNaN(slot.values[field])) slot.values[field] = null
    byStamp.set(String(stamp), slot)
  }
  return [...byStamp.values()].sort((left, right) => left.minutes - right.minutes)
}

function pointsFor(slots, key) {
  return slots.map((slot) => ({
    minutes: slot.minutes,
    label: slot.label,
    value: Object.prototype.hasOwnProperty.call(slot.values, key) ? slot.values[key] : null,
  }))
}

function hasValue(points) {
  return points.some((point) => point.value !== null)
}

function lastValue(points) {
  for (let index = points.length - 1; index >= 0; index -= 1) {
    if (points[index].value !== null) return points[index]
  }
  return null
}

export function shapeReadings({ chartRows = [], interRows = [], interError = null, polledAt, day, displayDay, polledAtDisplay }) {
  const chartSlots = pivot(
    chartRows,
    SERIES.filter((series) => series.panel !== "links").map((series) => series.key),
    "EffectiveTime",
    "FieldName",
    parseChartTime,
  )
  const linkSlots = pivot(
    interRows,
    SERIES.filter((series) => series.panel === "links").map((series) => series.key),
    "Effective_Date",
    "Field_Name",
    parseInterTime,
  )
  const slotsFor = (panelId) => (panelId === "links" ? linkSlots : chartSlots)

  const panels = []
  for (const panel of PANELS) {
    const slots = slotsFor(panel.id)
    const series = panel.keys
      .map((key) => {
        const meta = byKey.get(key)
        const points = pointsFor(slots, key)
        if (!hasValue(points)) return null
        return { key, label: meta.label, kind: meta.kind, color: meta.color, points }
      })
      .filter(Boolean)
    if (series.length) panels.push({ id: panel.id, title: panel.title, unit: panel.unit, series })
  }

  const headlines = HEADLINES.map((key) => {
    const meta = byKey.get(key)
    const latest = lastValue(pointsFor(chartSlots, key))
    return {
      key,
      label: meta.label,
      kind: meta.kind,
      unit: meta.unit,
      value: latest ? latest.value : null,
      time: latest ? latest.label : null,
    }
  })

  const empty = SERIES.filter((series) => series.panel !== "links")
    .filter((series) => !hasValue(pointsFor(chartSlots, series.key)))
    .map((series) => ({ key: series.key, label: series.label, kind: series.kind }))

  return {
    polledAt,
    polledAtDisplay,
    day,
    displayDay,
    region: "ALL",
    headlines,
    empty,
    interError,
    panels,
  }
}

async function getJson(url) {
  const response = await fetch(url, {
    headers: {
      Accept: "application/json",
      "User-Agent": "Mozilla/5.0",
      "Eirgrid-Content-Request": "Nextjs",
    },
    signal: AbortSignal.timeout(20000),
    cache: "no-store",
  })
  if (!response.ok) throw new Error("dashboard status")
  return response.json()
}

export async function loadDay(now = new Date()) {
  const day = dublinStamp(now)
  const chartUrl = new URL(CHART)
  chartUrl.searchParams.set("region", "ALL")
  chartUrl.searchParams.set("chartType", "default")
  chartUrl.searchParams.set("dateRange", "day")
  chartUrl.searchParams.set("dateFrom", day.chart)
  chartUrl.searchParams.set("dateTo", day.chart)
  chartUrl.searchParams.set(
    "areas",
    "windactual,windforecast,solaractual,solarforecast,demandactual,co2intensity,co2emission",
  )
  const chart = await getJson(chartUrl)
  let interRows = []
  let interError = null
  try {
    const inter = await getJson(`${INTERCONN}/${day.start}/${day.end}/ALL`)
    if (inter && typeof inter === "object" && !Array.isArray(inter) && inter.error) {
      interError = "The interconnector request did not succeed."
    } else {
      interRows = Array.isArray(inter?.Rows) ? inter.Rows : []
    }
  } catch {
    interError = "The interconnector request did not succeed."
  }
  return shapeReadings({
    chartRows: Array.isArray(chart?.Rows) ? chart.Rows : [],
    interRows,
    interError,
    polledAt: now.toISOString(),
    polledAtDisplay: dublinClock(now),
    day: day.iso,
    displayDay: day.display,
  })
}
