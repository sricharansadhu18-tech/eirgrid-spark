import { LineChart, formatReading } from "../components/charts"
import { Refresh } from "../components/refresh"
import { loadDay } from "../lib/dashboard"

export const dynamic = "force-dynamic"

export default async function Page() {
  let readings = null
  let failed = false
  try {
    readings = await loadDay()
  } catch {
    failed = true
  }

  return (
    <main>
      <header className="band">
        <div className="wrap">
          <p className="kicker">All-island system · 15-minute readings</p>
          <h1>Ireland&apos;s electricity today</h1>
          <p className="lede">
            Wind, solar, demand, carbon and the interconnectors, read from the EirGrid Smart Grid Dashboard
            for one day. A blank hour stays blank. A forecast is not an outturn.
          </p>
          <div className="meta">
            {readings ? (
              <>
                <span>{readings.displayDay}</span>
                <span>Polled {readings.polledAtDisplay}</span>
              </>
            ) : (
              <span>Waiting on the dashboard</span>
            )}
            <Refresh />
          </div>
        </div>
      </header>

      <div className="wrap body">
        {failed ? (
          <p className="notice">The Smart Grid Dashboard did not answer. Refresh to try again.</p>
        ) : null}

        {readings ? (
          <>
            <section className="stats" aria-label="Latest published readings">
              {readings.headlines.map((item) => (
                <article key={item.key}>
                  <h2>{item.label}</h2>
                  <p className="value">{formatReading(item.value, item.unit)}</p>
                  <p className="when">{item.time ? `${item.time} Ireland · ${item.kind}` : "No published value"}</p>
                </article>
              ))}
            </section>

            {readings.empty.length ? (
              <p className="notice">
                These fields came back with no values, so they are not drawn as zero:{" "}
                {readings.empty.map((series) => `${series.label} (${series.kind})`).join(", ")}.
              </p>
            ) : null}

            {readings.panels.map((panel) => (
              <section key={panel.id} className="panel">
                <div className="panel-head">
                  <h2>{panel.title}</h2>
                  <span>{panel.unit}</span>
                </div>
                <LineChart panel={panel} />
              </section>
            ))}

            {readings.interError ? <p className="notice">{readings.interError}</p> : null}
          </>
        ) : null}

        <footer>
          <p>
            Wind and solar actuals, demand, CO2 intensity and CO2 emissions are the dashboard&apos;s published
            numbers. Wind and solar forecasts are the dashboard&apos;s forecasts, drawn with a dashed line.
            CO2 emissions are the published tonnes-per-hour rate. Positive interconnector flow is an import.
            A negative solar reading is left as it arrived. Later hours stay blank when the dashboard has not
            published them.
          </p>
          <p>
            <a href="https://github.com/sricharansadhu18-tech/eirgrid-spark">Source and the history pipeline</a>
            {" · "}
            Supported by EirGrid Group Data.
          </p>
        </footer>
      </div>
    </main>
  )
}
