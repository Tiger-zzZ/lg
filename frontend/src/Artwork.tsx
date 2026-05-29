const paths = {
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  plus: 'M5 12h14M12 5v14',
  chevron: 'm7 10 5 5 5-5',
  upRight: 'M6 18 18 6M7 6h11v11',
  down: 'M12 3v13m5-5-5 5-5-5M4 16v5h16v-5',
  check: 'm4 12 5 5L20 6',
  search: 'M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0ZM15 15l6 6',
  leaf: 'M4 20 14 10M6 18C-1 5 16 7 20 3c2 13-5 19-14 15Z',
  books: 'M4 4v16M8 4v16M12 6v14M15 5l5 14',
  grid: 'M5 4h14l3 11H2ZM12 4v11M4 9h16M12 15v5m-4 0h8',
  team: 'M9 6a3 3 0 1 0 6 0 3 3 0 1 0-6 0ZM2 18a3 3 0 1 0 6 0 3 3 0 1 0-6 0ZM16 18a3 3 0 1 0 6 0 3 3 0 1 0-6 0ZM8 18h8M6 15l4-6m4 0 4 6',
  file: 'M14 3H5v18h14V8Zm0 0v5h5M9 12h6m-6 4h4',
}

export function Icon({ name, size = 18 }: { name: keyof typeof paths; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
    <path d={paths[name]} />
  </svg>
}

export function Mark() {
  return <img alt="" src="/mark.svg" width="30" height="30" />
}

// Repeated contour lines follow each ridge and fade at the horizon.
export function Landscape() {
  return <svg className="landscape" viewBox="0 0 520 126" aria-hidden="true">
    <defs>
      <linearGradient id="horizon">
        <stop stopColor="white" stopOpacity="0" />
        <stop offset=".24" stopColor="white" />
        <stop offset=".76" stopColor="white" />
        <stop offset="1" stopColor="white" stopOpacity="0" />
      </linearGradient>
      <mask id="mist"><rect width="520" height="126" fill="url(#horizon)" /></mask>
    </defs>
    <g mask="url(#mist)">
      <circle cx="303" cy="49" r="25" fill="#e99364" />
      <g fill="none" stroke="#7f9d91" strokeWidth=".8">
        {[18, 22, 26, 30, 34].map((y,i) => <path key={y} d={`M${92+i*16} ${y+15}h${36+i*9}m8 0h12`} opacity=".43"/>)}
        <path d="m226 22q5 0 8 4 1-6 8-7m-28 10q4 0 6 3 1-4 5-5m18 6q4-1 7 2 2-4 6-4" stroke="#28584e" strokeWidth="1.4" />
      </g>
      {[
        ['#9eb9ad', 'M0 94Q100 66 150 75C189 82 215 43 245 46S274 61 302 58 339 49 359 54 435 93 520 69'],
        ['#568779', 'M0 67Q57 81 93 69C142 53 136 60 183 70S221 90 282 83 354 41 392 57 424 58 520 69'],
        ['#205648', 'M0 98C62 109 110 62 155 79S197 87 227 101 304 95 354 82 391 94 423 76 472 84 520 82'],
        ['#143e36', 'M0 99Q83 88 128 99T238 114C298 124 323 94 363 101S467 86 520 102'],
      ].map(([color, path], i) => <g key={color} stroke={color} strokeWidth=".85">
        <path fill="var(--paper)" stroke="none" d={path + 'V180H0Z'} />
        {Array.from({length: 20}, (_, j) => <path key={j} fill="none" d={path}
          transform={`translate(${(i%2 ? -1 : 1)*j*1.9} ${j*2.8})`} />)}
      </g>)}
    </g>
  </svg>
}
