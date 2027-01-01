export function City() {
  return (
    <svg
      viewBox="0 0 720 365"
      aria-hidden="true"
      className="city"
      preserveAspectRatio="xMidYMax meet"
    >
      <circle cx="507" cy="126" r="83" fill="#ffca81" />
      <g fill="none" stroke="#def0eb" strokeWidth="3" strokeLinecap="round">
        <path d="M98 80h120m-59-10h90m305 21h95m-43-10h76M35 115h119" />
      </g>
      <path
        fill="#8bc5c3"
        d="M0 177Q65 155 148 171T300 163T510 177T720 152V290H0Z"
      />
      <g fill="#5b9ea5">
        {Array.from({ length: 25 }, (_, i) => (
          <rect
            key={i}
            x={i * 30}
            y={171 - Math.sin(i * 16) * 34}
            width={22 + (i % 4) * 3}
            height={110}
          />
        ))}
      </g>
      <g fill="none" stroke="#265d72" strokeWidth="2.6" strokeLinecap="round">
        <path d="M220 114q9 -2 15 6q5 -10 15 -10m-42 -16q7 0 10 5q4 -7 10 -7m320 32q9 -3 15 4q3 -9 13 -9" />
      </g>
      <path fill="#245a71" d="M0 225h720v81H0z" />
      <g stroke="#1e5064" strokeWidth="3" fill="#ffefce">
        <path d="M171 260v-76h378v76zm-8-76 30-15h334l30 15z" />
        <path
          d="M301 171v-53h118v53zM294 118h132v-9H294zm8-9q4-53 58-64q54 11 58 64"
          fill="#397987"
        />
        <path d="M350 44V29h20v15m-24-15 14-14 14 14zM360 15V1" />
        <path
          d="M360 46q-30 17-32 63m32-63q30 17 32 63m-32-63v63"
          stroke="#ffdaa1"
          fill="none"
        />
        <path d="M265 259v-85h190v85zM250 174l110-50 110 50zM271 165l89-32 89 32z" />
        {Array.from({ length: 7 }, (_, i) => (
          <path key={i} d={`M${310 + i * 15} 143v-20h8v20`} />
        ))}
        <rect x="279" y="182" width="162" height="76" fill="#22556a" />
        {Array.from({ length: 8 }, (_, i) => (
          <rect key={i} x={276 + i * 22.6} y="181" width="10" height="75" />
        ))}
        {[190, 210, 230, 475, 495, 515].map((x) => (
          <g key={x} fill="#397987">
            <rect x={x} y="197" width="9" height="22" />
            <rect x={x} y="229" width="9" height="21" />
          </g>
        ))}
        <path d="M259 254h202v8H259zm-12 8h226v8H247zm-11 8h248v8H236z" />
      </g>
      {[0, 720].map((x, i) => (
        <g key={i} transform={`translate(${x},0) scale(${i ? -1 : 1},1)`}>
          {[0, 41, 87, 125, 168, 210].map((x, n) => (
            <g key={x}>
              <circle
                cx={x}
                cy={216 + n * 6}
                r={46 - n * 4}
                fill={n % 2 ? "#206c70" : "#194858"}
              />
              <path
                d={`M${x} 275v-65l9 15`}
                fill="none"
                stroke="#123f52"
                strokeWidth="4"
              />
            </g>
          ))}
        </g>
      ))}
      <path fill="#143a50" d="M0 250q160-24 285 27h150q120-47 285-27v45H0z" />
      <path fill="#408494" d="M0 287h720v78H0z" />
      <path
        fill="#add5cc"
        d="M200 287h320l-88 9 41 4-117 6 45 9-127-11 54-6z"
      />
      <path
        stroke="#b1dcd5"
        strokeWidth="3"
        d="M15 297h111m-49 11h94m318 9h156m-196 16h82m-207-7h61m-206 22h140m258 5h146"
      />
    </svg>
  );
}
