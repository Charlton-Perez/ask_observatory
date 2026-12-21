import { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import styles from './Outlook.module.css'

const LEVEL_LABEL = { likely: 'Record likely', possible: 'Outside chance', near: 'Near record' }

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

function DayTable({ days }) {
  return (
    <table className={styles.table}>
      <thead>
        <tr>
          <th>Day</th>
          <th>Forecast max</th>
          <th>Record max for date</th>
          <th>Forecast min</th>
          <th>Record min for date</th>
          <th>Rain</th>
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
            <td>{d.record_Tx_hi ? `${temp(d.record_Tx_hi.value)} (${d.record_Tx_hi.date.slice(0, 4)})` : '–'}</td>
            <td>
              {temp(d.Tn?.central)}
              {range(d.Tn) && <span className={styles.range}>{range(d.Tn)}</span>}
            </td>
            <td>{d.record_Tn_lo ? `${temp(d.record_Tn_lo.value)} (${d.record_Tn_lo.date.slice(0, 4)})` : '–'}</td>
            <td>{d.RR ? `${d.RR.central.toFixed(1)} mm` : d.pop != null ? `${d.pop}%` : '–'}</td>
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
                  <span className={`${styles.level} ${styles[it.level]}`}>{LEVEL_LABEL[it.level] ?? it.level}</span>
                  <div className={styles.itemText}><ReactMarkdown>{it.text}</ReactMarkdown></div>
                </li>
              ))}
            </ul>
          )}
          {outlook.summary && <p className={styles.summary}>{outlook.summary}</p>}

          {outlook.days?.length > 0 && (
            <details className={styles.details}>
              <summary>Day by day: forecast against the records for each date</summary>
              <DayTable days={outlook.days} />
              <p className={styles.note}>
                Observatory days run 09–09 UTC. Ranges are the Met Office forecast uncertainty bounds.
              </p>
            </details>
          )}

          <footer className={styles.foot}>
            <strong>{outlook.attribution}</strong>{' '}
            {outlook.disclaimer}
            <span className={styles.meta}>
              {outlook.forecast_issued && <> Forecast run {fmtIssued(outlook.forecast_issued)}.</>}
              {outlook.observations_to && <> Observatory record to {fmtDay(outlook.observations_to)}.</>}
            </span>
          </footer>
        </>
      )}
    </section>
  )
}
