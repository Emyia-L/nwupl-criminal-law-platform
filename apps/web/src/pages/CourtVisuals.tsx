export type CourtRole = 'judge' | 'prosecutor' | 'defender' | 'witness';
export type CharacterPose = 'idle' | 'evidence' | 'law' | 'rebuttal';

export const ROLE_META: Record<CourtRole, { label: string; title: string; accent: string }> = {
  judge: { label: '审判长', title: '审判长 · 主持庭审', accent: '#dc2626' },
  prosecutor: { label: '公诉人', title: '公诉人 · 提起公诉', accent: '#2563eb' },
  defender: { label: '辩护人', title: '辩护人 · 依法辩护', accent: '#0d9488' },
  witness: { label: '证人', title: '出庭证人 · 如实作证', accent: '#d97706' },
};

export function CourtPanoramaSVG() {
  return (
    <svg
      className="cr-panorama-svg"
      viewBox="0 0 1440 810"
      preserveAspectRatio="xMidYMid slice"
      aria-label="高精度刑事法庭全景"
    >
      <defs>
        <linearGradient id="wallGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#21140d" />
          <stop offset="45%" stopColor="#3f281b" />
          <stop offset="100%" stopColor="#1e120b" />
        </linearGradient>
        <linearGradient id="woodPanel" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#633e28" />
          <stop offset="50%" stopColor="#4c2f1e" />
          <stop offset="100%" stopColor="#311d12" />
        </linearGradient>
        <linearGradient id="benchGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#72482f" />
          <stop offset="60%" stopColor="#4c2e1c" />
          <stop offset="100%" stopColor="#301c11" />
        </linearGradient>
        <linearGradient id="floorGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#35251c" />
          <stop offset="50%" stopColor="#523d30" />
          <stop offset="100%" stopColor="#241913" />
        </linearGradient>
        <linearGradient id="carpetGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#7f1d1d" />
          <stop offset="100%" stopColor="#450a0a" />
        </linearGradient>
        <radialGradient id="topGlow" cx="50%" cy="10%" r="62%">
          <stop offset="0%" stopColor="#fef08a" stopOpacity="0.38" />
          <stop offset="48%" stopColor="#f59e0b" stopOpacity="0.12" />
          <stop offset="100%" stopColor="#000000" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="sunBeam" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#fef3c7" stopOpacity="0.18" />
          <stop offset="100%" stopColor="#fef3c7" stopOpacity="0" />
        </linearGradient>
        <linearGradient id="goldGrad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#fef9c3" />
          <stop offset="50%" stopColor="#eab308" />
          <stop offset="100%" stopColor="#a16207" />
        </linearGradient>
        <radialGradient id="lampGlow" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#fef08a" stopOpacity="0.7" />
          <stop offset="100%" stopColor="#f59e0b" stopOpacity="0" />
        </radialGradient>
      </defs>

      {/* Back Wall */}
      <rect width="1440" height="500" fill="url(#wallGrad)" />
      <rect width="1440" height="500" fill="url(#topGlow)" />

      {/* Volumetric Ceiling Light Beams */}
      <polygon points="480,50 960,50 1120,520 320,520" fill="url(#sunBeam)" />
      <polygon points="180,50 380,50 440,520 80,520" fill="url(#sunBeam)" opacity="0.55" />
      <polygon points="1060,50 1260,50 1360,520 1000,520" fill="url(#sunBeam)" opacity="0.55" />

      {/* Wall Pilasters & Recessed Wainscoting */}
      {[80, 230, 380, 1060, 1210, 1360].map((x) => (
        <g key={x}>
          <rect x={x - 18} y="56" width="36" height="444" fill="#352014" stroke="#784f34" strokeWidth="1.5" />
          <rect x={x - 9} y="76" width="18" height="404" fill="#4f3321" opacity="0.72" />
          <rect x={x - 22} y="56" width="44" height="10" fill="#8b5e3c" />
        </g>
      ))}
      <rect x="445" y="66" width="550" height="340" rx="8" fill="url(#woodPanel)" stroke="#9e6d47" strokeWidth="2.5" />
      <rect x="462" y="82" width="516" height="308" rx="4" fill="none" stroke="#d4a36a" strokeOpacity="0.45" strokeWidth="1.4" />

      {/* Coffered Ceiling & Warm Lights */}
      <rect x="0" y="0" width="1440" height="54" fill="#180f09" />
      <line x1="0" y1="54" x2="1440" y2="54" stroke="#855838" strokeWidth="2" />
      {[240, 480, 720, 960, 1200].map((x) => (
        <g key={x}>
          <ellipse cx={x} cy="54" rx="42" ry="8" fill="#fef9c3" opacity="0.88" />
          <ellipse cx={x} cy="64" rx="82" ry="22" fill="#fde68a" opacity="0.18" />
        </g>
      ))}

      {/* Grand Center Emblem & Justice Scales */}
      <g transform="translate(720 176)">
        <circle r="66" fill="#7f1d1d" stroke="url(#goldGrad)" strokeWidth="5" />
        <circle r="54" fill="none" stroke="#fde047" strokeWidth="1.5" strokeDasharray="4 3" opacity="0.88" />
        <path d="M0 -34 V28 M-30 28 H30 M-34 -16 H34" stroke="url(#goldGrad)" strokeWidth="3.6" strokeLinecap="round" />
        <path d="M-28 -16 L-39 8 H-17 Z M28 -16 L17 8 H39 Z" fill="none" stroke="url(#goldGrad)" strokeWidth="2.4" strokeLinejoin="round" />
        <path d="M-40 9 Q-28 17 -16 9 M16 9 Q28 17 40 9" fill="none" stroke="#fef08a" strokeWidth="2.4" />
        <circle cx="0" cy="-37" r="4.5" fill="#fef9c3" />
      </g>
      <text x="720" y="274" textAnchor="middle" fill="#f6dba6" fontSize="22" fontWeight="700" letterSpacing="8" opacity="0.94">
        刑事审判庭
      </text>

      {/* Perspective Marble Floor & Center Crimson Carpet */}
      <polygon points="0,500 1440,500 1440,810 0,810" fill="url(#floorGrad)" />
      <polygon points="560,500 880,500 980,810 460,810" fill="url(#carpetGrad)" opacity="0.72" />
      <line x1="572" y1="500" x2="478" y2="810" stroke="#eab308" strokeOpacity="0.45" strokeWidth="2" />
      <line x1="868" y1="500" x2="962" y2="810" stroke="#eab308" strokeOpacity="0.45" strokeWidth="2" />
      {[180, 360, 540, 900, 1080, 1260].map((x) => (
        <line key={x} x1={x} y1="500" x2={720 + (x - 720) * 1.7} y2="810" stroke="#8c6d58" strokeOpacity="0.2" strokeWidth="1.5" />
      ))}

      {/* Raised Judge's Bench */}
      <g>
        <polygon points="370,502 1070,502 1108,538 332,538" fill="#291910" stroke="#754d32" strokeWidth="1.6" />
        <rect x="410" y="366" width="620" height="136" rx="6" fill="url(#benchGrad)" stroke="#a8754e" strokeWidth="2.2" />
        <rect x="430" y="384" width="580" height="100" rx="4" fill="none" stroke="#d4a36a" strokeOpacity="0.4" strokeWidth="1.3" />
        <rect x="398" y="356" width="644" height="16" rx="3" fill="#855537" stroke="#b9865e" strokeWidth="1.4" />
        {/* Judge & Assessor Chairs */}
        <rect x="682" y="294" width="76" height="62" rx="12" fill="#181210" stroke="#69462f" strokeWidth="2.2" />
        <rect x="548" y="310" width="62" height="46" rx="10" fill="#181210" stroke="#573926" strokeWidth="1.6" />
        <rect x="830" y="310" width="62" height="46" rx="10" fill="#181210" stroke="#573926" strokeWidth="1.6" />
        {/* Brass Nameplate & Gavel */}
        <rect x="670" y="408" width="100" height="28" rx="4" fill="#1b120c" stroke="url(#goldGrad)" strokeWidth="1.8" />
        <text x="720" y="427" textAnchor="middle" fill="#fef08a" fontSize="14.5" fontWeight="700" letterSpacing="4">
          审判长
        </text>
        <rect x="786" y="347" width="30" height="9" rx="3" fill="#92400e" />
        <rect x="798" y="333" width="16" height="10" rx="2.5" fill="#b45309" stroke="#fde047" strokeWidth="0.9" />
        <line x1="806" y1="343" x2="824" y2="354" stroke="#92400e" strokeWidth="3.2" strokeLinecap="round" />
      </g>

      {/* Left: Prosecutor Desk + Warm Lamp */}
      <g>
        <polygon points="70,548 426,520 462,674 38,712" fill="url(#benchGrad)" stroke="#9e6d47" strokeWidth="2.2" />
        <polygon points="58,538 434,510 442,528 64,558" fill="#86573a" stroke="#be8c64" strokeWidth="1.4" />
        <rect x="190" y="582" width="104" height="28" rx="4" fill="#172554" stroke="#93c5fd" strokeWidth="1.6" />
        <text x="242" y="601" textAnchor="middle" fill="#eff6ff" fontSize="14" fontWeight="700" letterSpacing="4">
          公诉人
        </text>
        <circle cx="140" cy="512" r="46" fill="url(#lampGlow)" />
        <path d="M138 532 V506 Q138 496 154 496" fill="none" stroke="#d4a36a" strokeWidth="3" />
        <path d="M142 496 Q156 488 170 498 Z" fill="#166534" stroke="#86efac" strokeWidth="1" />
        <polygon points="325,522 392,517 398,530 330,535" fill="#991b1b" />
      </g>

      {/* Right: Defense Counsel Desk + Warm Lamp */}
      <g>
        <polygon points="1014,520 1370,548 1402,712 978,674" fill="url(#benchGrad)" stroke="#9e6d47" strokeWidth="2.2" />
        <polygon points="1006,510 1382,538 1376,558 998,528" fill="#86573a" stroke="#be8c64" strokeWidth="1.4" />
        <rect x="1146" y="582" width="104" height="28" rx="4" fill="#134e4a" stroke="#5eead4" strokeWidth="1.6" />
        <text x="1198" y="601" textAnchor="middle" fill="#f0fdfa" fontSize="14" fontWeight="700" letterSpacing="4">
          辩护人
        </text>
        <circle cx="1300" cy="512" r="46" fill="url(#lampGlow)" />
        <path d="M1302 532 V506 Q1302 496 1286 496" fill="none" stroke="#d4a36a" strokeWidth="3" />
        <path d="M1298 496 Q1284 488 1270 498 Z" fill="#166534" stroke="#86efac" strokeWidth="1" />
        <polygon points="1048,517 1115,522 1110,535 1042,530" fill="#1f2937" />
      </g>

      {/* Center Witness Box */}
      <g>
        <rect x="624" y="556" width="192" height="108" rx="7" fill="#4f3321" stroke="#a6754e" strokeWidth="2.2" />
        <rect x="614" y="546" width="212" height="14" rx="3" fill="#825336" />
        <rect x="672" y="590" width="96" height="28" rx="4" fill="#451a03" stroke="#fcd34d" strokeWidth="1.4" />
        <text x="720" y="609" textAnchor="middle" fill="#fef3c7" fontSize="14" fontWeight="700" letterSpacing="4">
          证人席
        </text>
        <path d="M720 546 Q720 522 734 518" fill="none" stroke="#e4e4e7" strokeWidth="2.8" strokeLinecap="round" />
        <circle cx="736" cy="517" r="4.5" fill="#27272a" />
      </g>

      {/* Dramatic Vignette */}
      <rect width="1440" height="810" fill="none" stroke="#000000" strokeOpacity="0.34" strokeWidth="36" />
    </svg>
  );
}

export function StickRolePortrait({
  role,
  side = 'left',
  pose = 'idle',
}: {
  role: CourtRole;
  side?: 'left' | 'right';
  pose?: CharacterPose;
}) {
  const flip = side === 'right' ? 'scale(-1, 1) translate(-240, 0)' : undefined;

  return (
    <svg
      className="cr-stick-svg"
      viewBox="0 0 240 300"
      aria-label={ROLE_META[role].label}
    >
      <g transform={flip}>
        {/* Kinetic Aura when hovering student strategy poses */}
        {pose === 'evidence' && (
          <g opacity="0.88">
            <circle cx="192" cy="126" r="28" fill="#38bdf8" opacity="0.22" />
            <circle cx="192" cy="126" r="18" fill="#38bdf8" opacity="0.18" />
          </g>
        )}
        {pose === 'law' && (
          <g opacity="0.92">
            <circle cx="188" cy="108" r="30" fill="#a855f7" opacity="0.22" />
            <path d="M188 84 V122 M170 96 H206" stroke="#fde047" strokeWidth="2.8" strokeLinecap="round" />
            <path d="M172 96 L165 110 H179 Z M204 96 L197 110 H211 Z" fill="none" stroke="#fde047" strokeWidth="2" />
          </g>
        )}
        {pose === 'rebuttal' && (
          <g opacity="0.95">
            <line x1="168" y1="90" x2="230" y2="66" stroke="#f97316" strokeWidth="3.5" strokeLinecap="round" />
            <line x1="176" y1="118" x2="236" y2="112" stroke="#ef4444" strokeWidth="4" strokeLinecap="round" />
            <line x1="170" y1="146" x2="228" y2="162" stroke="#facc15" strokeWidth="3" strokeLinecap="round" />
          </g>
        )}

        {/* Ground Shadow */}
        <ellipse cx="115" cy="282" rx="68" ry="10" fill="#000000" opacity="0.28" />

        {/* Stick-Figure Legs */}
        <line x1="98" y1="210" x2="90" y2="276" stroke="#0f172a" strokeWidth="7.5" strokeLinecap="round" />
        <line x1="132" y1="210" x2="140" y2="276" stroke="#0f172a" strokeWidth="7.5" strokeLinecap="round" />
        <ellipse cx="86" cy="278" rx="12" ry="5.5" fill="#090d16" />
        <ellipse cx="144" cy="278" rx="12" ry="5.5" fill="#090d16" />

        {/* JUDGE */}
        {role === 'judge' && (
          <g>
            <path d="M70 116 L160 116 L178 232 L52 232 Z" fill="#111827" stroke="#374151" strokeWidth="2.5" strokeLinejoin="round" />
            <path d="M102 116 L128 116 L122 224 L108 224 Z" fill="#b91c1c" />
            <path d="M96 116 L115 138 L134 116 Z" fill="#dc2626" />
            {[146, 165, 184, 203].map((y) => (
              <circle key={y} cx="115" cy={y} r="3.2" fill="#facc15" />
            ))}
            <circle cx="142" cy="148" r="7.5" fill="#facc15" stroke="#92400e" strokeWidth="1.6" />
            <path d="M72 126 L50 176 L68 188" fill="none" stroke="#111827" strokeWidth="13" strokeLinecap="round" strokeLinejoin="round" />
            <circle cx="70" cy="189" r="6.5" fill="#fde68a" stroke="#1e293b" strokeWidth="2" />
            <path d="M156 126 L184 156 L196 126" fill="none" stroke="#111827" strokeWidth="13" strokeLinecap="round" strokeLinejoin="round" />
            <circle cx="196" cy="124" r="6.5" fill="#fde68a" stroke="#1e293b" strokeWidth="2" />
            <line x1="196" y1="124" x2="205" y2="92" stroke="#92400e" strokeWidth="5.5" strokeLinecap="round" />
            <rect x="186" y="79" width="34" height="15" rx="4" transform="rotate(-14 203 86)" fill="#b45309" stroke="#fde047" strokeWidth="1.6" />
          </g>
        )}

        {/* PROSECUTOR */}
        {role === 'prosecutor' && (
          <g>
            <path d="M74 116 L156 116 L164 220 L66 220 Z" fill="#1e3a8a" stroke="#172554" strokeWidth="2.5" strokeLinejoin="round" />
            <polygon points="98,116 132,116 115,164" fill="#ffffff" />
            <polygon points="111,120 119,120 122,162 115,172 108,162" fill="#dc2626" />
            <circle cx="140" cy="142" r="7" fill="#fbbf24" stroke="#92400e" strokeWidth="1.5" />
            {/* Left Arm */}
            <path d="M76 128 L54 168 L78 178" fill="none" stroke="#1e3a8a" strokeWidth="11.5" strokeLinecap="round" strokeLinejoin="round" />
            {pose !== 'evidence' && (
              <rect x="54" y="160" width="34" height="44" rx="3.5" fill="#b91c1c" stroke="#fca5a5" strokeWidth="1.6" />
            )}
            {/* Right Arm changes dynamically by pose! */}
            {pose === 'evidence' ? (
              <g>
                <path d="M154 128 L178 148 L192 128" fill="none" stroke="#1e3a8a" strokeWidth="11.5" strokeLinecap="round" strokeLinejoin="round" />
                <rect x="176" y="102" width="34" height="44" rx="4" fill="#dc2626" stroke="#fef08a" strokeWidth="2" />
                <line x1="183" y1="116" x2="203" y2="116" stroke="#fef9c3" strokeWidth="2" />
                <line x1="183" y1="126" x2="200" y2="126" stroke="#fef9c3" strokeWidth="2" />
              </g>
            ) : pose === 'law' ? (
              <g>
                <path d="M154 128 L174 152 L188 122" fill="none" stroke="#1e3a8a" strokeWidth="11.5" strokeLinecap="round" strokeLinejoin="round" />
                <circle cx="188" cy="120" r="6.5" fill="#fde68a" stroke="#1e293b" strokeWidth="2" />
              </g>
            ) : pose === 'rebuttal' ? (
              <g>
                <path d="M154 126 L188 124 L222 114" fill="none" stroke="#1e3a8a" strokeWidth="12" strokeLinecap="round" strokeLinejoin="round" />
                <circle cx="224" cy="113" r="7" fill="#fde68a" stroke="#dc2626" strokeWidth="2.2" />
              </g>
            ) : (
              <g>
                <path d="M154 128 L182 146 L206 136" fill="none" stroke="#1e3a8a" strokeWidth="11.5" strokeLinecap="round" strokeLinejoin="round" />
                <circle cx="208" cy="135" r="6.5" fill="#fde68a" stroke="#1e293b" strokeWidth="2" />
              </g>
            )}
          </g>
        )}

        {/* DEFENDER */}
        {role === 'defender' && (
          <g>
            <path d="M72 116 L158 116 L172 228 L58 228 Z" fill="#18181b" stroke="#3f3f46" strokeWidth="2.5" strokeLinejoin="round" />
            <path d="M98 116 L132 116 L126 158 L115 150 L104 158 Z" fill="#f8fafc" stroke="#cbd5e1" strokeWidth="1.6" />
            <circle cx="140" cy="146" r="7" fill="#e2e8f0" stroke="#0f766e" strokeWidth="1.8" />
            {/* Left Arm */}
            <path d="M74 128 L52 170 L78 180" fill="none" stroke="#18181b" strokeWidth="11.5" strokeLinecap="round" strokeLinejoin="round" />
            {pose !== 'evidence' && (
              <rect x="52" y="162" width="34" height="42" rx="3.5" fill="#0f766e" stroke="#5eead4" strokeWidth="1.6" />
            )}
            {/* Right Arm changes dynamically by pose! */}
            {pose === 'evidence' ? (
              <g>
                <path d="M156 128 L180 148 L194 128" fill="none" stroke="#18181b" strokeWidth="11.5" strokeLinecap="round" strokeLinejoin="round" />
                <rect x="178" y="102" width="34" height="44" rx="4" fill="#0f766e" stroke="#fef08a" strokeWidth="2" />
                <line x1="185" y1="116" x2="205" y2="116" stroke="#ccfbf1" strokeWidth="2" />
                <line x1="185" y1="126" x2="202" y2="126" stroke="#ccfbf1" strokeWidth="2" />
              </g>
            ) : pose === 'law' ? (
              <g>
                <path d="M156 128 L174 152 L188 122" fill="none" stroke="#18181b" strokeWidth="11.5" strokeLinecap="round" strokeLinejoin="round" />
                <circle cx="188" cy="120" r="6.5" fill="#fde68a" stroke="#1e293b" strokeWidth="2" />
              </g>
            ) : pose === 'rebuttal' ? (
              <g>
                <path d="M156 126 L190 122 L224 112" fill="none" stroke="#18181b" strokeWidth="12" strokeLinecap="round" strokeLinejoin="round" />
                <circle cx="226" cy="111" r="7" fill="#fde68a" stroke="#0d9488" strokeWidth="2.2" />
              </g>
            ) : (
              <g>
                <path d="M156 128 L182 146 L206 134" fill="none" stroke="#18181b" strokeWidth="11.5" strokeLinecap="round" strokeLinejoin="round" />
                <circle cx="208" cy="133" r="6.5" fill="#fde68a" stroke="#1e293b" strokeWidth="2" />
              </g>
            )}
          </g>
        )}

        {/* WITNESS */}
        {role === 'witness' && (
          <g>
            <path d="M76 118 L154 118 L160 220 L70 220 Z" fill="#78716c" stroke="#57534e" strokeWidth="2.5" strokeLinejoin="round" />
            <polygon points="100,118 130,118 115,156" fill="#f5f5f4" />
            <rect x="122" y="140" width="30" height="18" rx="3" fill="#fef3c7" stroke="#d97706" strokeWidth="1.5" />
            <text x="137" y="153" textAnchor="middle" fill="#92400e" fontSize="10" fontWeight="700">
              证人
            </text>
            <path d="M78 130 L58 172 L78 184" fill="none" stroke="#78716c" strokeWidth="10.5" strokeLinecap="round" strokeLinejoin="round" />
            <path d="M152 130 L178 150 L186 120" fill="none" stroke="#78716c" strokeWidth="10.5" strokeLinecap="round" strokeLinejoin="round" />
            <circle cx="186" cy="118" r="6.5" fill="#fde68a" stroke="#1e293b" strokeWidth="2" />
          </g>
        )}

        {/* Head & Expressive Face (reacts to pose!) */}
        <circle cx="115" cy="70" r="35" fill="#fffbeb" stroke="#0f172a" strokeWidth="4" />
        <path d="M84 58 Q115 26 146 58" fill="none" stroke="#0f172a" strokeWidth="4.5" strokeLinecap="round" />
        <circle cx="104" cy="70" r="3.6" fill="#0f172a" />
        <circle cx="128" cy="70" r="3.6" fill="#0f172a" />

        {pose === 'rebuttal' ? (
          <>
            <line x1="94" y1="56" x2="112" y2="63" stroke="#0f172a" strokeWidth="3.2" strokeLinecap="round" />
            <line x1="120" y1="63" x2="138" y2="56" stroke="#0f172a" strokeWidth="3.2" strokeLinecap="round" />
            <ellipse cx="116" cy="87" rx="7" ry="4.5" fill="#7f1d1d" stroke="#0f172a" strokeWidth="2" />
          </>
        ) : pose === 'evidence' ? (
          <>
            <line x1="96" y1="59" x2="110" y2="60" stroke="#0f172a" strokeWidth="2.6" strokeLinecap="round" />
            <line x1="122" y1="60" x2="136" y2="57" stroke="#0f172a" strokeWidth="2.6" strokeLinecap="round" />
            <path d="M106 86 Q116 91 128 84" fill="none" stroke="#0f172a" strokeWidth="2.6" strokeLinecap="round" />
          </>
        ) : pose === 'law' ? (
          <>
            <path d="M96 60 Q103 55 110 60" fill="none" stroke="#0f172a" strokeWidth="2.4" strokeLinecap="round" />
            <path d="M122 60 Q129 55 136 60" fill="none" stroke="#0f172a" strokeWidth="2.4" strokeLinecap="round" />
            <line x1="107" y1="86" x2="125" y2="86" stroke="#0f172a" strokeWidth="2.6" strokeLinecap="round" />
          </>
        ) : role === 'judge' ? (
          <>
            <line x1="96" y1="61" x2="110" y2="62" stroke="#0f172a" strokeWidth="2.6" strokeLinecap="round" />
            <line x1="122" y1="62" x2="136" y2="61" stroke="#0f172a" strokeWidth="2.6" strokeLinecap="round" />
            <line x1="106" y1="86" x2="124" y2="86" stroke="#0f172a" strokeWidth="2.6" strokeLinecap="round" />
          </>
        ) : role === 'witness' ? (
          <>
            <path d="M96 62 Q103 58 110 62" fill="none" stroke="#0f172a" strokeWidth="2.2" strokeLinecap="round" />
            <path d="M122 62 Q129 58 136 62" fill="none" stroke="#0f172a" strokeWidth="2.2" strokeLinecap="round" />
            <ellipse cx="116" cy="86" rx="5" ry="3.5" fill="none" stroke="#0f172a" strokeWidth="2.2" />
          </>
        ) : (
          <>
            <line x1="96" y1="59" x2="110" y2="63" stroke="#0f172a" strokeWidth="2.6" strokeLinecap="round" />
            <line x1="122" y1="63" x2="136" y2="59" stroke="#0f172a" strokeWidth="2.6" strokeLinecap="round" />
            <path d="M106 85 Q116 90 127 84" fill="none" stroke="#0f172a" strokeWidth="2.5" strokeLinecap="round" />
          </>
        )}
      </g>
    </svg>
  );
}
