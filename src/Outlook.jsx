import { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import styles from './Outlook.module.css'

const LEVEL_LABEL = { likely: 'Record likely', possible: 'Outside chance', near: 'Near record' }
const SCOPE_LABEL = { year: 'Year so far', season: 'Season so far' }

// The server supplies badge text and tone; the fallbacks cover older responses.
const badge = it => it.badge
  ? { label: it.badge, style: it.tone }
  : SCOPE_LABEL[it.scope]
    ? { label: SCOPE_LABEL[it.scope], style: 'notable' }
    : { label: LEVEL_LABEL[it.level] ?? it.level, style: it.level }

const fmtDay = iso => new Date(iso + 'T12:00:00Z')
  .toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })

const fmtIssued = iso => {
  if (!iso) return null
  const d = new Date(iso)
  return isNaN(d) ? iso : d.toLocaleString('en-GB', {
    hour: '2-digit', minute: '2-digit', day: 'numeric', month: 'short', timeZone: 'Europe/London',
  })
}

const temp = v => (v == null ? '–' : `${v.toFixed(1)}°`)
const range = x => (x?.low != null && x?.high != null ? `${temp(x.low)} to ${temp(x.high)}` : null)

function DayTable({ days, period }) {
  return (
    <table className={styles.table}>
      <thead>
        <tr>
          <th>Day</th>
          <th>Forecast max</th>
          <th>Average max</th>
          <th>Forecast min</th>
          <th>Average min</th>
          <th>Forecast rain</th>
          <th>Average rain</th>
        </tr>
      </thead>
      <tbody>
        {days.map(d => (
          <tr key={d.date}>
            <td>{fmtDay(d.date)}</td>
            <td>
              {temp(d.Tx?.central)}
              {range(d.Tx) && <span className={styles.range}>{range(d.Tx)}</span>}
            </td>
            <td title={`${period} average`}>{temp(d.clim?.Tx)}</td>
            <td>
              {temp(d.Tn?.central)}
              {range(d.Tn) && <span className={styles.range}>{range(d.Tn)}</span>}
            </td>
            <td title={`${period} average`}>{temp(d.clim?.Tn)}</td>
            <td>
              {d.RR ? `${d.RR.central.toFixed(1)} mm` : '–'}
              {d.RR?.high != null && d.RR.high > 0 && (
                <span className={styles.range}>{`${d.RR.low.toFixed(1)} to ${d.RR.high.toFixed(1)} mm`}</span>
              )}
            </td>
            <td title={`${period} average`}>{d.clim?.RR != null ? `${d.clim.RR.toFixed(1)} mm` : '–'}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export default function Outlook({ outlook, loading, compact }) {
  const [expanded, setExpanded] = useState(false)

  if (loading) return <div className={styles.quiet}>Checking the Met Office forecast for potential records…</div>
  if (!outlook) return null
  if (outlook.status !== 'ok') {
    const why = outlook.reason === 'not_configured' ? 'not yet configured' : 'unavailable right now'
    return <div className={styles.quiet}>The forecast records outlook is {why}.</div>
  }

  const showBody = !compact || expanded
  return (
    <section className={styles.card} aria-label="Records to watch">
      <div className={styles.head}>
        <span className={styles.tag}>Records to watch</span>
        {outlook.sample && <span className={styles.sample}>Sample data</span>}
        <h2 className={styles.headline}>{outlook.headline}</h2>
        {compact && (
          <button className={styles.toggle} onClick={() => setExpanded(e => !e)}>
            {expanded ? 'Hide' : 'Show'}
          </button>
        )}
      </div>

      {showBody && (
        <>
          {outlook.items.length > 0 && (
            <ul className={styles.items}>
              {outlook.items.map((it, i) => (
                <li key={i} className={styles.item}>
                  <span className={`${styles.level} ${styles[badge(it).style]}`}>{badge(it).label}</span>
                  <div className={styles.itemText}><ReactMarkdown>{it.text}</ReactMarkdown></div>
                </li>
              ))}
            </ul>
          )}
          {outlook.summary && <p className={styles.summary}>{outlook.summary}</p>}

          {outlook.days?.length > 0 && (
            <details className={styles.details}>
              <summary>Day by day: forecast against the average</summary>
              <DayTable days={outlook.days} period={outlook.normals_period ?? '1991–2020'} />
              {outlook.month_records?.items?.length > 0 && (
                <p className={styles.records}>
                  <strong>{outlook.month_records.month} records:</strong>{' '}
                  {outlook.month_records.items.map((r, i) => (
                    <span key={r.label}>
                      {i > 0 && ' · '}
                      {r.label} {r.text}
                    </span>
                  ))}
                </p>
              )}
              <p className={styles.note}>
                Observatory days run 09–09 UTC. Forecast values are the median of the Met Office blended
                probabilistic forecast; ranges are its 10th to 90th percentiles. Averages are the observatory's{' '}
                {outlook.normals_period ?? '1991–2020'} means for the time of year (each date ±7 days).
              </p>
            </details>
          )}

          <footer className={styles.foot}>
            <strong>{outlook.attribution}</strong>{' '}
            {outlook.disclaimer}
            <span className={styles.meta}>
              {outlook.forecast_issued && <> Forecast from {fmtIssued(outlook.forecast_issued)}.</>}
              {outlook.observations_to && <> Observatory record to {fmtDay(outlook.observations_to)}.</>}
            </span>
          </footer>
        </>
      )}
    </section>
  )
}
