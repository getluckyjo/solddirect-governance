/* Password gate for the management accounts (Vercel Routing Middleware).

   Every path is gated except the unlock form's POST target and the font, logo and
   icon the gate page itself shows. The password lives only in the Vercel project's
   SITE_PASSWORD environment variable, never in this repository. If SITE_PASSWORD
   is not set, the site stays shut: there is no fallback password.

   The cookie holds a salted SHA-256 of the password, never the password, so
   changing SITE_PASSWORD signs everyone out. */

let passThrough; // undefined = not yet tried, null = unavailable
async function cont() {
  if (passThrough === undefined) {
    try {
      ({ next: passThrough } = await import('@vercel/functions'));
    } catch {
      passThrough = null;
    }
  }
  return passThrough ? passThrough() : undefined;
}

const COOKIE = 'sd_accounts';
const SALT = 'sold-direct-accounts:';
const MAX_AGE = 60 * 60 * 24 * 14; // 14 days
const OPEN = (p) => p.startsWith('/_vercel/') || p.startsWith('/assets/') || p === '/robots.txt';

async function sha256(s) {
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

function readCookie(header, name) {
  for (const part of (header || '').split(';')) {
    const [k, ...v] = part.trim().split('=');
    if (k === name) return v.join('=');
  }
  return null;
}

/** Compare without stopping at the first difference. */
function same(a, b) {
  if (typeof a !== 'string' || typeof b !== 'string' || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

export default async function middleware(request) {
  const url = new URL(request.url);
  if (OPEN(url.pathname)) return await cont();

  const pw = process.env.SITE_PASSWORD;
  if (!pw) return page('/', 'closed');
  const token = await sha256(SALT + pw);

  if (url.pathname === '/__signout') {
    return new Response(null, {
      status: 303,
      headers: { Location: '/', 'Set-Cookie': `${COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0` },
    });
  }

  if (same(readCookie(request.headers.get('cookie'), COOKIE), token)) {
    if (url.pathname === '/__unlock') return new Response(null, { status: 303, headers: { Location: '/' } });
    return await cont();
  }

  if (url.pathname === '/__unlock' && request.method === 'POST') {
    let supplied = '';
    let dest = '/';
    try {
      const form = await request.formData();
      supplied = String(form.get('password') || '');
      const raw = String(form.get('next') || '/');
      dest = raw.startsWith('/') && !raw.startsWith('//') ? raw : '/';
    } catch { /* treat as a wrong password */ }
    if (same(await sha256(SALT + supplied), token)) {
      return new Response(null, {
        status: 303,
        headers: {
          Location: dest,
          'Set-Cookie': `${COOKIE}=${token}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${MAX_AGE}`,
        },
      });
    }
    return page(dest, 'retry');
  }

  return page(url.pathname + url.search, 'ask');
}

function page(dest, state) {
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const form = state === 'closed'
    ? '<p class="err">These accounts are not open yet.</p>'
    : `${state === 'retry' ? '<p class="err">That password is not right. Try again.</p>' : ''}
    <form method="POST" action="/__unlock">
      <input type="hidden" name="next" value="${esc(dest)}">
      <label for="pw" class="sr">Password</label>
      <input id="pw" name="password" type="password" placeholder="Password" autocomplete="current-password" autofocus required>
      <button type="submit">Open the accounts</button>
    </form>`;
  return new Response(`<!DOCTYPE html>
<html lang="en-ZA"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>Sold Direct · Management accounts</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 24px 16px; background: #0B172B;
         color: #FFFFFF; font-family: "Inclusive Sans", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
  main { width: 100%; max-width: 25rem; text-align: center; }
  img { height: 40px; width: auto; margin: 0 auto 22px; display: block; }
  h1 { font-family: "Bricolage Grotesque", system-ui, sans-serif; font-weight: 700; font-size: 2rem; line-height: 1.1; margin: 0 0 10px; }
  h1 span { color: #36B44A; }
  p { margin: 0 0 22px; color: rgba(255,255,255,.75); font-size: .95rem; line-height: 1.55; }
  form { display: grid; gap: 10px; }
  input { width: 100%; height: 50px; padding: 0 18px; font-size: 1rem; border-radius: 12px; border: 1px solid rgba(255,255,255,.25);
          background: rgba(255,255,255,.06); color: #FFFFFF; }
  input::placeholder { color: rgba(255,255,255,.45); }
  input:focus-visible { outline: 3px solid #36B44A; outline-offset: 2px; }
  button { height: 50px; border: 0; border-radius: 12px; background: #36B44A; color: #FFFFFF; font-weight: 700; font-size: 1rem; cursor: pointer; }
  button:hover { background: #2C9940; }
  button:focus-visible { outline: 3px solid #FFFFFF; outline-offset: 2px; }
  .err { color: #FFD9D0; }
  .sr { position: absolute; left: -9999px; }
  .foot { margin: 26px 0 0; font-size: .78rem; color: rgba(255,255,255,.5); }
</style></head>
<body>
  <main>
    <img src="/assets/logo-white.svg" alt="Sold Direct">
    <h1>Management <span>accounts</span></h1>
    <p>For the directors and shareholders of Sold Direct. Enter the password you were given.</p>
    ${form}
    <p class="foot">Sold Direct (Pty) Ltd · confidential · unaudited</p>
  </main>
</body></html>`, {
    status: state === 'closed' ? 503 : 401,
    headers: { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store', 'x-robots-tag': 'noindex, nofollow' },
  });
}
