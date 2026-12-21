import Papa from 'papaparse'

// Numeric fields held per day. Summary statistics (normals, extremes, records)
// are precomputed by scripts/build_stats.py, so the browser only needs to
// parse the CSV into a day index for the chat tools.
export const FIELDS = [
  'Tx', 'Tn', 'Tdry', 'Twet', 'Pmsl', 'RH', 'RR', 'rd', 'sss', 'sd_cm', 'af', 'gf', 'ff_ms', 'dd', 'ww',
  'Pstn', 'VP', 'Ptemp', 'Tdew', 'Tg', 'Ts', 'Tc', 'Tbar', 'Tdiur',
  'E5', 'E10', 'E20', 'E30', 'E50', 'E1m',
  'ggx_ms', 'ggx_ms1', 'cc2', 'Rdur', 'RR_gl', 'RR_int', 'skz', 'tev', 'srad', 'N8',
]

function num(v) {
  const n = parseFloat(v)
  return isNaN(n) ? null : n
}

const pad = n => String(n).padStart(2, '0')

export function parseCSV(text) {
  const { data } = Papa.parse(text, {
    header: true,
    skipEmptyLines: true,
    transformHeader: h => h.trim(),
    // Trace rainfall (< 0.05 mm) is recorded as 'tr' — treat as 0.0 by WMO
    // convention so those days count in totals, means and dry-spell runs.
    transform: (v, field) => (field === 'RR' && String(v).trim().toLowerCase() === 'tr') ? '0.0' : v,
  })
  return data
}

// "YYYY-MM-DD" → { date, Tx, Tn, ... }
export function buildDayIndex(rows) {
  const index = {}
  for (const row of rows) {
    const year = parseInt(row.year), month = parseInt(row.month), day = parseInt(row.day)
    if (!year || !month || !day) continue
    const key = `${year}-${pad(month)}-${pad(day)}`
    const entry = { date: key }
    for (const f of FIELDS) entry[f] = num(row[f])
    index[key] = entry
  }
  return index
}
