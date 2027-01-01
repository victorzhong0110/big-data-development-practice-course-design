// Abstract, clearly synthetic placeholder artwork. Never used for real/non-synthetic data.
function hash(text) {
  let h = 2166136261;
  for (let i = 0; i < String(text).length; i += 1) {
    h ^= String(text).charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return Math.abs(h);
}

function rainWindow() {
  const rain = Array.from({ length: 42 }, (_, i) => {
    const x = 40 + ((i * 137) % 1500);
    const y = 20 + ((i * 211) % 760);
    const len = 46 + (i % 5) * 14;
    return `<line x1="${x}" y1="${y}" x2="${x - 12}" y2="${y + len}" stroke="#a9d9cf" stroke-opacity="${0.10 + (i % 4) * 0.05}" stroke-width="2"/>`;
  }).join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#071512"/><stop offset="0.55" stop-color="#123128"/><stop offset="1" stop-color="#2a0d10"/></linearGradient>
    <linearGradient id="win" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8a3b2e"/><stop offset="0.55" stop-color="#3d6b58"/><stop offset="1" stop-color="#0c1c18"/></linearGradient>
    <radialGradient id="lamp" cx="0.62" cy="0.38" r="0.5"><stop offset="0" stop-color="#ffd9a0" stop-opacity="0.55"/><stop offset="1" stop-color="#ffd9a0" stop-opacity="0"/></radialGradient>
  </defs>
  <rect width="1600" height="900" fill="url(#bg)"/>
  <rect x="320" y="60" width="780" height="640" rx="8" fill="url(#win)" opacity="0.9"/>
  <g stroke="#06100d" stroke-width="18" opacity="0.85"><line x1="710" y1="60" x2="710" y2="700"/><line x1="320" y1="380" x2="1100" y2="380"/></g>
  <circle cx="1000" cy="330" r="330" fill="url(#lamp)"/>
  <g fill="#050908">
    <circle cx="1235" cy="325" r="76"/>
    <path d="M1120 900c0-230 58-390 118-390s116 170 116 390z"/>
  </g>
  <path d="M0 720c260-80 540-60 820 10 260 65 510 45 780-30v200H0z" fill="#040807" opacity="0.85"/>
  ${rain}
</svg>`;
}

function warmDuo() {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMid slice">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2b160f"/><stop offset="0.5" stop-color="#7a3d22"/><stop offset="1" stop-color="#1b0d0a"/></linearGradient>
    <radialGradient id="glow" cx="0.42" cy="0.34" r="0.55"><stop offset="0" stop-color="#ffcf87" stop-opacity="0.75"/><stop offset="1" stop-color="#ffcf87" stop-opacity="0"/></radialGradient>
  </defs>
  <rect width="1600" height="900" fill="url(#bg)"/>
  <rect x="150" y="90" width="420" height="520" rx="6" fill="#ffd89b" opacity="0.18"/>
  <circle cx="640" cy="350" r="420" fill="url(#glow)"/>
  <g fill="#19100c">
    <circle cx="700" cy="390" r="78"/>
    <path d="M565 900c0-260 60-430 135-430s135 170 135 430z"/>
    <circle cx="905" cy="420" r="70"/>
    <path d="M800 900c0-230 48-390 105-390s105 160 105 390z"/>
  </g>
  <rect x="1010" y="140" width="360" height="470" fill="#3b2018" opacity="0.65"/>
  <rect width="1600" height="900" fill="#160b08" opacity="0.22"/>
</svg>`;
}

function warmStill(variant) {
  const shift = 60 * variant;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 506" preserveAspectRatio="xMidYMid slice">
  <defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#5c2e1a"/><stop offset="0.55" stop-color="#b4693a"/><stop offset="1" stop-color="#24110b"/></linearGradient></defs>
  <rect width="900" height="506" fill="url(#bg)"/>
  <circle cx="${290 + shift}" cy="200" r="150" fill="#ffd9a8" opacity="0.35"/>
  <rect x="${520 - shift}" y="90" width="190" height="330" fill="#20100a" opacity="0.65"/>
  <path d="M0 430c180-40 360-30 540 8 140 28 260 20 360-12v80H0z" fill="#120a07" opacity="0.8"/>
</svg>`;
}

function seaSummer() {
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1400 700" preserveAspectRatio="xMidYMid slice">
  <defs>
    <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f2b36b"/><stop offset="0.55" stop-color="#f6d6a8"/><stop offset="1" stop-color="#5fa59c"/></linearGradient>
    <linearGradient id="sea" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2f7f80"/><stop offset="1" stop-color="#0b3b45"/></linearGradient>
  </defs>
  <rect width="1400" height="700" fill="url(#sky)"/>
  <circle cx="1040" cy="210" r="82" fill="#fff1cc" opacity="0.85"/>
  <rect y="360" width="1400" height="340" fill="url(#sea)"/>
  <path d="M0 410c120-24 240 20 360 0s240-26 360 0 240 18 360-4 210-10 320 8v-40H0z" fill="#b9e1d6" opacity="0.4"/>
  <g fill="#17312f" opacity="0.85"><circle cx="520" cy="392" r="20"/><path d="M500 470c0-42 8-66 20-66s20 24 20 66z"/><circle cx="600" cy="402" r="17"/><path d="M584 470c0-36 6-56 16-56s16 20 16 56z"/></g>
</svg>`;
}

function cityNight() {
  const buildings = Array.from({ length: 12 }, (_, i) => {
    const w = 60 + ((i * 37) % 56);
    const h = 150 + ((i * 97) % 260);
    const x = i * 118 + 10;
    const y = 390 - h;
    return `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="#101b30"/><rect x="${x + 12}" y="${y + 22}" width="10" height="14" fill="#ffcf70" opacity="${0.35 + (i % 3) * 0.2}"/><rect x="${x + 34}" y="${y + 62}" width="10" height="14" fill="#7fe3ff" opacity="${0.25 + (i % 4) * 0.15}"/>`;
  }).join('');
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1400 700" preserveAspectRatio="xMidYMid slice">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#080d1d"/><stop offset="0.6" stop-color="#18243f"/><stop offset="1" stop-color="#060a14"/></linearGradient>
    <linearGradient id="road" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1d2942"/><stop offset="1" stop-color="#070b13"/></linearGradient>
  </defs>
  <rect width="1400" height="700" fill="url(#bg)"/>
  <circle cx="1120" cy="120" r="46" fill="#dfe9ff" opacity="0.55"/>
  ${buildings}
  <rect y="390" width="1400" height="310" fill="url(#road)"/>
  <g opacity="0.55"><rect x="560" y="440" width="280" height="8" fill="#ff7d6b"/><rect x="620" y="470" width="160" height="6" fill="#6fe7ff"/><rect x="500" y="510" width="380" height="5" fill="#ffd27a" opacity="0.5"/></g>
  <g fill="#050810"><rect x="660" y="350" width="120" height="56" rx="16"/><circle cx="690" cy="412" r="18"/><circle cx="752" cy="412" r="18"/></g>
</svg>`;
}

function generic(kind) {
  const h = hash(kind);
  const palettes = [
    ['#0f2027', '#203a43', '#2c5364'],
    ['#2b1826', '#5a2544', '#c06c84'],
    ['#1d2618', '#3f5b34', '#b6c88a'],
    ['#231a12', '#5d3b22', '#d6a267'],
    ['#14192b', '#2a3a6a', '#7ea2d8'],
    ['#26140f', '#6b2d22', '#d78b6b'],
  ];
  const p = palettes[h % palettes.length];
  const cx = 180 + (h % 240);
  const cy = 130 + ((h >> 3) % 160);
  const r = 90 + ((h >> 5) % 110);
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 360" preserveAspectRatio="xMidYMid slice">
  <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${p[0]}"/><stop offset="0.55" stop-color="${p[1]}"/><stop offset="1" stop-color="${p[2]}"/></linearGradient></defs>
  <rect width="600" height="360" fill="url(#g)"/>
  <circle cx="${cx}" cy="${cy}" r="${r}" fill="${p[2]}" opacity="0.35"/>
  <path d="M0 ${230 + (h % 50)}c120-40 240 26 360 4s180-38 240-6v160H0z" fill="${p[0]}" opacity="0.75"/>
  <rect x="${40 + (h % 120)}" y="${60 + (h % 60)}" width="${150 + (h % 90)}" height="${90 + (h % 70)}" fill="${p[1]}" opacity="0.35"/>
</svg>`;
}

export function artSvg(kind) {
  if (!kind) return null;
  const key = String(kind);
  if (key === 'rain-window') return rainWindow();
  if (key === 'warm-duo') return warmDuo();
  if (key === 'warm-still-1') return warmStill(1);
  if (key === 'warm-still-2') return warmStill(2);
  if (key === 'warm-still-3') return warmStill(3);
  if (key === 'sea-summer') return seaSummer();
  if (key === 'city-night') return cityNight();
  return generic(key);
}

export function artUrl(kind) {
  const svg = artSvg(kind);
  return svg ? `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}` : null;
}
