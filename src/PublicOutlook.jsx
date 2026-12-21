import { useEffect, useState } from 'react'
import Outlook from './Outlook'
import styles from './App.module.css'

const OBSERVATORY_URL = 'https://research.reading.ac.uk/meteorology/atmospheric-observatory/'

// Public page (/outlook): the records card only, no token, no chat. Under plain
// `vite`, ?outlook=sample shows public/dev/outlook_sample.json.
export default function PublicOutlook() {
  const [outlook, setOutlook] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const sample = import.meta.env.DEV && new URLSearchParams(window.location.search).get('outlook') === 'sample'
    fetch(sample ? '/dev/outlook_sample.json' : '/api/outlook')
      .then(r => (r.ok ? r.json() : { status: 'unavailable' }))
      .catch(() => ({ status: 'unavailable' }))
      .then(o => { setOutlook(o); setLoading(false) })
  }, [])

  return (
    <div className={styles.shell}>
      <header className={styles.header}>
        <img className={styles.headerLogo} src="/uor-logo.png" alt="University of Reading" />
        <div className={styles.headerText}>
          <h1 className={styles.headerTitle}>Atmospheric Observatory</h1>
          <p className={styles.headerSub}>Records to watch: the Met Office forecast against 100+ years of records</p>
        </div>
        <a className={styles.headerLink} href={OBSERVATORY_URL} target="_blank" rel="noreferrer">
          About the Observatory &rarr;
        </a>
      </header>
      <main className={styles.main}>
        <Outlook outlook={outlook} loading={loading} />
      </main>
    </div>
  )
}
