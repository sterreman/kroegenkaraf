/* Kroeg & Karaf: een ingestuurde foto opnieuw opbouwen voor hij op Drive gaat.

   Het fotoformulier controleerde al dat een bestand begint als een jpg, png of
   webp. Maar achter of tussen de beelddata kan nog van alles zitten: een tweede
   bestand, verborgen tekst, metadata met de locatie. Deze module leest de
   structuur van het bestand en bouwt een nieuw bestand met alleen wat nodig is
   om het beeld te tonen. Al de rest valt weg. Klopt de structuur niet, dan is
   het geen foto en weigeren we hem.

   Wat blijft:
   - jpg: de beelddata en de tabellen om ze te decoderen, het kleurprofiel (ICC),
     de JFIF- en Adobe-kop, en uit de exif alleen de oriëntatie (anders staat een
     staande gsm-foto op zijn kant). Geen locatie, geen toestel, geen commentaar.
   - png: de beeldchunks en de kleurinformatie. Geen tekstchunks, geen exif.
   - webp: het beeld (ook met transparantie) en het kleurprofiel. Geen exif of
     xmp. Bewegende webp weigeren we: een cafefoto beweegt niet.

   Alles na het einde van het beeld (na EOI, IEND of de RIFF-lengte) valt weg.
   Geen externe pakketten: alleen bytes lezen en schrijven. */

export function schoneFoto(bytes, type) {
  const b = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  if (type === 'image/jpeg') return jpg(b);
  if (type === 'image/png') return png(b);
  if (type === 'image/webp') return webp(b);
  throw new Error('onbekend type');
}

function samen(delen) {
  const n = delen.reduce((s, d) => s + d.length, 0);
  const uit = new Uint8Array(n);
  let p = 0;
  for (const d of delen) { uit.set(d, p); p += d.length; }
  return uit;
}

/* ---------- jpg ---------- */

// Markers zonder lengteveld: SOI, EOI, RST0-7, TEM.
const ZONDER_LENGTE = new Set([0xd8, 0xd9, 0x01, 0xd0, 0xd1, 0xd2, 0xd3, 0xd4, 0xd5, 0xd6, 0xd7]);
// Segmenten die het beeld nodig heeft: SOF0-15 (behalve DHT, JPG, DAC), DHT, DAC, DQT, DRI, DNL.
function nodig(m) {
  return (m >= 0xc0 && m <= 0xcf && m !== 0xc8) || m === 0xdb || m === 0xdd || m === 0xdc;
}

function jpg(b) {
  if (b[0] !== 0xff || b[1] !== 0xd8) throw new Error('jpg: geen SOI');
  const uit = [new Uint8Array([0xff, 0xd8])];
  let p = 2, frame = false, scan = false, orient = 0;
  while (true) {
    if (p >= b.length) throw new Error('jpg: geen einde');
    if (b[p] !== 0xff) throw new Error('jpg: marker verwacht');
    while (b[p] === 0xff) p++;            // opvulbytes voor een marker
    const m = b[p++];
    if (m === 0xd9) break;                  // EOI: einde van het beeld
    if (m === 0xd8 || ZONDER_LENGTE.has(m)) throw new Error('jpg: onverwachte marker');
    if (p + 2 > b.length) throw new Error('jpg: afgebroken');
    const len = (b[p] << 8) | b[p + 1];
    if (len < 2 || p + len > b.length) throw new Error('jpg: segment te lang');
    const seg = b.subarray(p - 2, p + len);  // marker + lengte + inhoud
    const inh = b.subarray(p + 2, p + len);
    p += len;

    if (m === 0xda) {                       // SOS: daarna volgen de beelddata
      if (!frame) throw new Error('jpg: scan zonder frame');
      uit.push(seg);
      const start = p;
      // Beelddata lopen tot de eerste marker die geen FF00 (opvulling) en geen RSTn is.
      while (true) {
        if (p + 1 >= b.length) throw new Error('jpg: beelddata zonder einde');
        if (b[p] === 0xff) {
          const v = b[p + 1];
          if (v === 0x00 || (v >= 0xd0 && v <= 0xd7)) { p += 2; continue; }
          if (v === 0xff) { p++; continue; }
          break;
        }
        p++;
      }
      uit.push(b.subarray(start, p));
      scan = true;
      continue;
    }
    if (nodig(m)) {
      if (m >= 0xc0 && m <= 0xcf && m !== 0xc4 && m !== 0xcc) frame = true;
      uit.push(seg);
    } else if (m === 0xe0 && tekst(inh, 0, 5) === 'JFIF\0') {
      uit.push(seg);
    } else if (m === 0xe2 && tekst(inh, 0, 12) === 'ICC_PROFILE\0') {
      uit.push(seg);
    } else if (m === 0xee && tekst(inh, 0, 5) === 'Adobe') {
      uit.push(seg);                        // kleurtransformatie, nodig voor sommige CMYK-jpg's
    } else if (m === 0xe1 && tekst(inh, 0, 6) === 'Exif\0\0') {
      orient = orientatie(inh.subarray(6)) || orient;
    }
    // Al de rest (COM, andere APPn, xmp, miniaturen) laten we vallen.
  }
  if (!frame || !scan) throw new Error('jpg: geen beeld');
  uit.push(new Uint8Array([0xff, 0xd9]));
  if (orient > 1 && orient <= 8) {
    // na de JFIF-kop als die er is, want die hoort meteen na SOI te staan
    const na = uit[1] && uit[1][1] === 0xe0 ? 2 : 1;
    uit.splice(na, 0, exifMetOrientatie(orient));
  }
  return samen(uit);
}

function tekst(b, van, tot) {
  let s = '';
  for (let i = van; i < tot && i < b.length; i++) s += String.fromCharCode(b[i]);
  return s;
}

/* De oriëntatie (tag 0x0112) uit IFD0 van een exif-blok, of 0. */
function orientatie(t) {
  try {
    if (t.length < 8) return 0;
    const le = t[0] === 0x49 && t[1] === 0x49;
    if (!le && !(t[0] === 0x4d && t[1] === 0x4d)) return 0;
    const u16 = i => le ? t[i] | (t[i + 1] << 8) : (t[i] << 8) | t[i + 1];
    const u32 = i => le ? (t[i] | (t[i + 1] << 8) | (t[i + 2] << 16) | (t[i + 3] << 24)) >>> 0
      : ((t[i] << 24) | (t[i + 1] << 16) | (t[i + 2] << 8) | t[i + 3]) >>> 0;
    const ifd = u32(4);
    if (ifd + 2 > t.length) return 0;
    const n = u16(ifd);
    for (let k = 0; k < n; k++) {
      const e = ifd + 2 + k * 12;
      if (e + 12 > t.length) return 0;
      if (u16(e) === 0x0112) return u16(e + 8);
    }
  } catch { /* kapotte exif: geen oriëntatie */ }
  return 0;
}

/* Een nieuw, minimaal APP1-segment met alleen de oriëntatie. */
function exifMetOrientatie(o) {
  const tiff = [0x4d, 0x4d, 0x00, 0x2a, 0, 0, 0, 8,  // big-endian, IFD0 op 8
    0x00, 0x01,                                        // 1 tag
    0x01, 0x12, 0x00, 0x03, 0, 0, 0, 1, 0x00, o, 0, 0, // Orientation, SHORT, 1, waarde
    0, 0, 0, 0];                                       // geen volgende IFD
  const inh = [0x45, 0x78, 0x69, 0x66, 0, 0, ...tiff]; // "Exif\0\0"
  const len = inh.length + 2;
  return new Uint8Array([0xff, 0xe1, len >> 8, len & 0xff, ...inh]);
}

/* ---------- png ---------- */

const PNG_SIG = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
const PNG_HOUDEN = new Set(['IHDR', 'PLTE', 'IDAT', 'IEND', 'tRNS', 'gAMA', 'cHRM', 'sRGB', 'iCCP', 'sBIT', 'pHYs']);

let crcTabel;
function crc32(b) {
  if (!crcTabel) {
    crcTabel = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      crcTabel[n] = c >>> 0;
    }
  }
  let c = 0xffffffff;
  for (let i = 0; i < b.length; i++) c = crcTabel[(c ^ b[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function png(b) {
  for (let i = 0; i < 8; i++) if (b[i] !== PNG_SIG[i]) throw new Error('png: geen handtekening');
  const uit = [b.subarray(0, 8)];
  let p = 8, eerste = true, idat = false;
  while (true) {
    if (p + 12 > b.length) throw new Error('png: geen IEND');
    const len = ((b[p] << 24) | (b[p + 1] << 16) | (b[p + 2] << 8) | b[p + 3]) >>> 0;
    if (p + 12 + len > b.length) throw new Error('png: chunk te lang');
    const naam = tekst(b, p + 4, p + 8);
    const crc = ((b[p + 8 + len] << 24) | (b[p + 9 + len] << 16) | (b[p + 10 + len] << 8) | b[p + 11 + len]) >>> 0;
    if (crc32(b.subarray(p + 4, p + 8 + len)) !== crc) throw new Error('png: crc klopt niet');
    if (eerste && naam !== 'IHDR') throw new Error('png: IHDR niet eerst');
    eerste = false;
    if (naam === 'acTL') throw new Error('png: bewegende png');
    if (naam === 'IDAT') idat = true;
    if (PNG_HOUDEN.has(naam)) uit.push(b.subarray(p, p + 12 + len));
    p += 12 + len;
    if (naam === 'IEND') break;   // al de rest erachter valt weg
  }
  if (!idat) throw new Error('png: geen beeld');
  return samen(uit);
}

/* ---------- webp ---------- */

function webp(b) {
  if (tekst(b, 0, 4) !== 'RIFF' || tekst(b, 8, 12) !== 'WEBP') throw new Error('webp: geen RIFF');
  const riff = (b[4] | (b[5] << 8) | (b[6] << 16) | (b[7] << 24)) >>> 0;
  const einde = 8 + riff;
  if (riff < 4 || einde > b.length) throw new Error('webp: lengte klopt niet');
  const delen = [];
  let p = 12, beeld = false, vp8x = null;
  while (p < einde) {
    if (p + 8 > einde) throw new Error('webp: afgebroken');
    const naam = tekst(b, p, p + 4);
    const len = (b[p + 4] | (b[p + 5] << 8) | (b[p + 6] << 16) | (b[p + 7] << 24)) >>> 0;
    const tot = p + 8 + len + (len & 1);
    if (p + 8 + len > einde) throw new Error('webp: chunk te lang');
    const chunk = b.slice(p, Math.min(tot, einde));
    if (naam === 'ANIM' || naam === 'ANMF') throw new Error('webp: bewegende webp');
    if (naam === 'VP8 ' || naam === 'VP8L') { beeld = true; delen.push(chunk); }
    else if (naam === 'ALPH' || naam === 'ICCP') delen.push(chunk);
    else if (naam === 'VP8X') { vp8x = chunk; delen.push(chunk); }
    // EXIF, XMP en onbekende chunks laten we vallen.
    p = tot;
  }
  if (!beeld) throw new Error('webp: geen beeld');
  if (vp8x) {
    // vlaggen: ICC (0x20) en alfa (0x10) blijven, exif (0x08), xmp (0x04) en animatie (0x02) gaan weg
    vp8x[8] &= 0x30;
    if (!delen.some(d => tekst(d, 0, 4) === 'ICCP')) vp8x[8] &= ~0x20;
  }
  const inh = samen(delen);
  const kop = new Uint8Array(12);
  kop.set([0x52, 0x49, 0x46, 0x46], 0);
  const n = inh.length + 4;
  kop.set([n & 0xff, (n >> 8) & 0xff, (n >> 16) & 0xff, (n >>> 24) & 0xff], 4);
  kop.set([0x57, 0x45, 0x42, 0x50], 8);
  return samen([kop, inh]);
}
