/* Kroeg & Karaf: Mijn cafés ("hier ben ik geweest" en "hier wil ik naartoe").

   Proefversie voor één gebruiker, de redactie. Aanmelden kan alleen met een code die
   naar het adres in het secret MELDING_AAN gaat; wie daar niet aan kan, komt er niet in.
   Gewone bezoekers krijgen geen cookie en zien de knoppen niet.

   POST /api/mijn/aanmelden   mailt een code (15 minuten geldig, één keer te gebruiken)
   POST /api/mijn/bevestig    {code} -> zet de cookies
   GET  /api/mijn             de lijst
   POST /api/mijn/zet         {id, lijst: 'geweest'|'wil', aan, n, g, u}
   POST /api/mijn/notitie     {id, notitie, n, g, u} (een lege notitie wist ze)
   POST /api/mijn/afmelden    wist de sessie en de cookies

   Opslag: het Durable Object Lijst, één exemplaar per gebruiker (nu alleen "redactie").
   Codes en sessies staan er alleen als hash in.

   Cookies: kkmijn_sessie (HttpOnly, alleen naar /api/mijn) en kkmijn (waarde 1, zodat
   de pagina weet dat ze de knoppen mag tonen). De server zet ze, en niet javascript:
   Safari wist wat javascript bewaart na een week zonder bezoek. */

import { brusselsDag } from './vraag.js';

const GEBRUIKER = 'redactie';
const CODE_MINUTEN = 15;
const CODES_PER_DAG = 10;
const SESSIE_DAGEN = 400;             // het maximum dat browsers toestaan; schuift op bij elk bezoek
const MAX_ZAKEN = 10000;
const MAX_NOTITIE = 2000;
const ALFABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';   // 32 tekens, zonder I, O, 0 en 1
const ID = /^KK\d{5}$/;
const SLUG = /^cafe\/[a-z0-9-]+\/[a-z0-9-]+$/;

const json = (data, status = 200, cookies = []) => {
  const h = new Headers({ 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
  cookies.forEach(c => h.append('Set-Cookie', c));
  return new Response(JSON.stringify(data), { status, headers: h });
};
const koekjes = (sessie, seconden) => [
  `kkmijn_sessie=${sessie}; Path=/api/mijn; Max-Age=${seconden}; HttpOnly; Secure; SameSite=Lax`,
  `kkmijn=1; Path=/; Max-Age=${seconden}; Secure; SameSite=Lax`,
];
const sessieUit = request => (/(?:^|;\s*)kkmijn_sessie=([0-9a-f]{64})(?:;|$)/
  .exec(request.headers.get('Cookie') || '') || [])[1] || '';

async function hash(s) {
  const b = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s));
  return [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, '0')).join('');
}

export async function mijn(request, env, { binnenLimiet, stuurMail }) {
  const url = new URL(request.url);
  const pad = url.pathname.replace(/\/$/, '');
  const lijst = env.LIJST.get(env.LIJST.idFromName(GEBRUIKER));
  const vraag = async (wat, data) => (await lijst.fetch('https://lijst/' + wat,
    { method: 'POST', body: JSON.stringify(data || {}) })).json();
  const sessie = sessieUit(request);

  if (pad === '/api/mijn' && request.method === 'GET') {
    const r = sessie ? await vraag('lees', { sessie: await hash(sessie) }) : { ok: false };
    if (!r.ok) return json({ ok: false, tekst: 'Niet aangemeld.' }, 401, koekjes('', 0));
    return json(r, 200, koekjes(sessie, SESSIE_DAGEN * 86400));
  }
  if (request.method !== 'POST') return json({ ok: false, tekst: 'Dat kan hier niet.' }, 405);
  // Alleen vanaf de eigen site: een browser stuurt bij een POST altijd Origin mee.
  if (request.headers.get('Origin') !== url.origin) {
    return json({ ok: false, tekst: 'Dit verzoek komt niet van Kroeg & Karaf.' }, 403);
  }
  let d = {};
  try { d = (await request.json()) || {}; } catch { /* leeg verzoek */ }

  if (pad === '/api/mijn/aanmelden' || pad === '/api/mijn/bevestig') {
    if (!(await binnenLimiet(request, env))) {
      return json({ ok: false, tekst: 'Even rustig. Probeer het over een minuut opnieuw.' }, 429);
    }
  }
  if (pad === '/api/mijn/aanmelden') {
    if (!env.MELDING_AAN || !env.MELDER) return json({ ok: false, tekst: 'Aanmelden lukt nu even niet.' }, 503);
    const code = [...crypto.getRandomValues(new Uint8Array(12))].map(x => ALFABET[x % 32]).join('');
    const r = await vraag('code', { code: await hash(code) });
    if (!r.ok) return json({ ok: false, tekst: 'Er zijn vandaag al te veel codes gevraagd. Probeer het morgen opnieuw.' }, 429);
    const mooi = code.match(/.{4}/g).join('-');
    try {
      await stuurMail(env, 'Aanmelden bij Mijn cafés', [
        'Open deze link om je aan te melden:',
        `${url.origin}/mijn#code=${mooi}`, '',
        `Of typ deze code op ${url.origin}/mijn:`, mooi, '',
        `De code werkt ${CODE_MINUTEN} minuten en maar één keer.`,
        'Heb je dit niet zelf gevraagd? Dan hoef je niets te doen.'].join('\n'));
    } catch (err) {
      console.error('code niet verstuurd', String(err).slice(0, 300));
      return json({ ok: false, tekst: 'De mail versturen lukte niet. Probeer het later opnieuw.' }, 502);
    }
    return json({ ok: true, tekst: 'De code is verstuurd naar het adres van de redactie.' });
  }
  if (pad === '/api/mijn/bevestig') {
    const code = String(d.code || '').toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 20);
    const nieuw = [...crypto.getRandomValues(new Uint8Array(32))].map(x => x.toString(16).padStart(2, '0')).join('');
    const r = await vraag('bevestig', { code: await hash(code), sessie: await hash(nieuw) });
    if (!r.ok) return json({ ok: false, tekst: 'Deze code klopt niet of is verlopen. Vraag een nieuwe.' }, 400);
    return json({ ok: true }, 200, koekjes(nieuw, SESSIE_DAGEN * 86400));
  }
  if (pad === '/api/mijn/afmelden') {
    if (sessie) await vraag('afmelden', { sessie: await hash(sessie) });
    return json({ ok: true }, 200, koekjes('', 0));
  }
  if (pad === '/api/mijn/notitie') {
    if (!sessie) return json({ ok: false, tekst: 'Niet aangemeld.' }, 401);
    if (!ID.test(d.id) || typeof d.notitie !== 'string') return json({ ok: false, tekst: 'Dat kwam niet goed door.' }, 400);
    const notitie = d.notitie.replace(/\r\n?/g, '\n').trim();
    if (notitie.length > MAX_NOTITIE) return json({ ok: false, tekst: `Een notitie mag hoogstens ${MAX_NOTITIE} tekens lang zijn.` }, 400);
    const r = await vraag('notitie', { sessie: await hash(sessie), id: d.id, notitie });
    return r.ok ? json(r) : json({ ok: false, tekst: r.tekst || 'Niet aangemeld.' }, r.tekst ? 400 : 401);
  }
  if (pad === '/api/mijn/zet') {
    if (!sessie) return json({ ok: false, tekst: 'Niet aangemeld.' }, 401);
    const kort = x => String(x || '').replace(/\s+/g, ' ').trim().slice(0, 120);
    if (!ID.test(d.id) || !['geweest', 'wil'].includes(d.lijst) || typeof d.aan !== 'boolean') {
      return json({ ok: false, tekst: 'Dat kwam niet goed door.' }, 400);
    }
    const r = await vraag('zet', { sessie: await hash(sessie), id: d.id, lijst: d.lijst, aan: d.aan,
      n: kort(d.n), g: kort(d.g), u: SLUG.test(d.u) ? d.u : '' });
    return r.ok ? json(r) : json({ ok: false, tekst: r.tekst || 'Niet aangemeld.' }, r.tekst ? 400 : 401);
  }
  return json({ ok: false, tekst: 'Onbekend adres.' }, 404);
}

/* Sleutels: c:<hash> een code (waarde: vervaltijd), s:<hash> een sessie (waarde: laatst
   gezien), z:<ID> een zaak {geweest?, wil?, notitie?, n, g, u} met de dag waarop je ze aanduidde.
   Naam en gemeente gaan mee, zodat een zaak die uit de gids verdwijnt leesbaar blijft. */
export class Lijst {
  constructor(state) { this.st = state.storage; }

  async fetch(request) {
    const wat = new URL(request.url).pathname.slice(1);
    const d = await request.json();
    const nu = Date.now();
    const vandaag = brusselsDag(nu);

    if (wat === 'code') {
      for (const [k, tot] of await this.st.list({ prefix: 'c:' })) if (tot < nu) await this.st.delete(k);
      const t = (await this.st.get('codes')) || {};
      const aantal = t.dag === vandaag ? t.aantal : 0;
      if (aantal >= CODES_PER_DAG) return Response.json({ ok: false });
      await this.st.put({ codes: { dag: vandaag, aantal: aantal + 1 }, ['c:' + d.code]: nu + CODE_MINUTEN * 60000 });
      return Response.json({ ok: true });
    }
    if (wat === 'bevestig') {
      const tot = await this.st.get('c:' + d.code);
      await this.st.delete('c:' + d.code);
      if (!tot || tot < nu) return Response.json({ ok: false });
      await this.st.put('s:' + d.sessie, nu);
      return Response.json({ ok: true });
    }
    const gezien = await this.st.get('s:' + d.sessie);
    if (!gezien || nu - gezien > SESSIE_DAGEN * 86400000) return Response.json({ ok: false });
    if (wat === 'afmelden') {
      await this.st.delete('s:' + d.sessie);
      return Response.json({ ok: true });
    }
    if (wat === 'lees') {
      if (nu - gezien > 86400000) await this.st.put('s:' + d.sessie, nu);
      const zaken = {};
      for (const [k, z] of await this.st.list({ prefix: 'z:' })) zaken[k.slice(2)] = z;
      return Response.json({ ok: true, zaken });
    }
    if (wat === 'zet') {
      const k = 'z:' + d.id;
      const oud = await this.st.get(k);
      if (!oud && d.aan && (await this.st.list({ prefix: 'z:' })).size >= MAX_ZAKEN) {
        return Response.json({ ok: false, tekst: 'Je lijst zit vol.' });
      }
      const z = { ...(oud || {}), n: d.n || oud?.n || '', g: d.g || oud?.g || '', u: d.u || oud?.u || '' };
      if (d.aan) z[d.lijst] = z[d.lijst] || vandaag; else delete z[d.lijst];
      // Geweest: dan hoeft het niet meer op het verlanglijstje.
      if (d.aan && d.lijst === 'geweest') delete z.wil;
      // Een notitie blijft bewaard als je beide knoppen uitzet: zo gaat ze niet per ongeluk verloren.
      if (z.geweest || z.wil || z.notitie) await this.st.put(k, z); else await this.st.delete(k);
      return Response.json({ ok: true, zaak: { geweest: z.geweest || null, wil: z.wil || null, notitie: z.notitie || '' } });
    }
    if (wat === 'notitie') {
      const k = 'z:' + d.id;
      const z = await this.st.get(k);
      if (!z || !(z.geweest || z.wil)) return Response.json({ ok: false, tekst: 'Duid het café eerst aan.' });
      if (d.notitie) z.notitie = d.notitie; else delete z.notitie;
      await this.st.put(k, z);
      return Response.json({ ok: true, notitie: d.notitie });
    }
    return Response.json({ ok: false });
  }
}
