export const config = { runtime: 'edge' }

// POST { token } → 200 if it matches INVITE_TOKEN, else 401.
// The token is checked here rather than in the browser, so it is never shipped
// inside the public JS bundle.
export default async function handler(req) {
  if (req.method !== 'POST') return new Response('Method not allowed', { status: 405 })
  let token
  try { ({ token } = await req.json()) } catch { return new Response('Invalid JSON', { status: 400 }) }
  const ok = Boolean(process.env.INVITE_TOKEN) && token === process.env.INVITE_TOKEN
  return new Response(JSON.stringify({ ok }), {
    status: ok ? 200 : 401,
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' },
  })
}
