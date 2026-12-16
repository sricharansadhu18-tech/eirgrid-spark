import assert from "node:assert/strict"
import test from "node:test"

import { dublinStamp, shapeReadings } from "./dashboard.js"

test("Ireland time picks the Dublin calendar day", () => {
  const winter = dublinStamp(new Date("2026-12-16T23:30:00Z"))
  assert.equal(winter.iso, "2026-12-16")
  assert.equal(winter.chart, "16-Dec-2026")
  assert.equal(winter.start, "202612160000")

  const summer = dublinStamp(new Date("2026-07-16T23:30:00Z"))
  assert.equal(summer.iso, "2026-07-17")
  assert.equal(summer.chart, "17-Jul-2026")
})

test("a blank stays blank and a published zero stays zero", () => {
  const shaped = shapeReadings({
    chartRows: [
      { FieldName: "SOLAR_ACTUAL", EffectiveTime: "16-Dec-2026 00:00:00", Value: 0 },
      { FieldName: "SOLAR_ACTUAL", EffectiveTime: "16-Dec-2026 00:15:00", Value: null },
      { FieldName: "SOLAR_ACTUAL", EffectiveTime: "16-Dec-2026 12:00:00", Value: -4.5 },
      { FieldName: "NOT_A_FIELD", EffectiveTime: "16-Dec-2026 00:00:00", Value: 99 },
    ],
    day: "2026-12-16",
    displayDay: "16 December 2026",
    polledAt: "2026-12-16T19:45:00.000Z",
    polledAtDisplay: "16 Dec 2026, 19:45:00 Dublin",
  })
  const solar = shaped.panels.find((panel) => panel.id === "power").series.find((series) => series.key === "SOLAR_ACTUAL")
  assert.deepEqual(
    solar.points.map((point) => point.value),
    [0, null, -4.5],
  )
  assert.equal(shaped.panels.some((panel) => panel.series.some((series) => series.key === "NOT_A_FIELD")), false)
  assert.equal(shaped.headlines.find((item) => item.key === "SOLAR_ACTUAL").value, -4.5)
})

test("forecasts stay separate from measured actuals", () => {
  const shaped = shapeReadings({
    chartRows: [
      { FieldName: "WIND_ACTUAL", EffectiveTime: "16-Dec-2026 01:00:00", Value: 100 },
      { FieldName: "WIND_FCAST", EffectiveTime: "16-Dec-2026 01:00:00", Value: 140 },
      { FieldName: "WIND_FCAST", EffectiveTime: "16-Dec-2026 23:00:00", Value: 180 },
    ],
  })
  const power = shaped.panels.find((panel) => panel.id === "power")
  const actual = power.series.find((series) => series.key === "WIND_ACTUAL")
  const forecast = power.series.find((series) => series.key === "WIND_FCAST")
  assert.equal(actual.kind, "measured")
  assert.equal(forecast.kind, "forecast")
  assert.equal(actual.points.filter((point) => point.value !== null).length, 1)
  assert.equal(forecast.points.filter((point) => point.value !== null).length, 2)
})

test("a series with no numbers is named and not drawn as zero", () => {
  const shaped = shapeReadings({
    chartRows: [{ FieldName: "SYSTEM_DEMAND", EffectiveTime: "16-Dec-2026 01:00:00", Value: 4500 }],
  })
  assert.equal(shaped.panels.some((panel) => panel.id === "intensity"), false)
  assert.ok(shaped.empty.some((series) => series.key === "CO2_INTENSITY"))
  assert.equal(shaped.headlines.find((item) => item.key === "CO2_INTENSITY").value, null)
})

test("a failed interconnector request does not become zero flow", () => {
  const shaped = shapeReadings({
    chartRows: [{ FieldName: "SYSTEM_DEMAND", EffectiveTime: "16-Dec-2026 01:00:00", Value: 4500 }],
    interError: "The interconnector request did not succeed.",
  })
  assert.equal(shaped.interError, "The interconnector request did not succeed.")
  assert.equal(shaped.panels.some((panel) => panel.id === "links"), false)
})
