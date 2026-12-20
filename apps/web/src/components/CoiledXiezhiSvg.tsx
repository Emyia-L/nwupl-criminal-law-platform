/**
 * Coiled Little Cinnabar Xiezhi (丹朱红砂蜷缩小獬豸)
 * Styled after classical Chinese woodblock / cinnabar seal line-art:
 * curled into a compact auspicious round form with single horn, cloud tail, and flame mane.
 */
export default function CoiledXiezhiSvg({
  size = 54,
  className = '',
}: {
  size?: number;
  className?: string;
}) {
  return (
    <svg
      viewBox="0 0 120 120"
      width={size}
      height={size}
      className={className}
      fill="none"
      aria-hidden="true"
    >
      <defs>
        <radialGradient id="xzPaperGlow" cx="50%" cy="48%" r="52%">
          <stop offset="0%" stopColor="#fffaf0" />
          <stop offset="72%" stopColor="#f5e6c8" />
          <stop offset="100%" stopColor="#e8d1a7" />
        </radialGradient>
        <linearGradient id="xzCinnabar" x1="15%" y1="10%" x2="88%" y2="90%">
          <stop offset="0%" stopColor="#cf3528" />
          <stop offset="55%" stopColor="#b3271d" />
          <stop offset="100%" stopColor="#891a13" />
        </linearGradient>
      </defs>

      {/* Ancient Xuan-paper & Cinnabar Seal Medallion Base */}
      <circle cx="60" cy="60" r="55" fill="url(#xzPaperGlow)" stroke="url(#xzCinnabar)" strokeWidth="3.2" />
      <circle
        cx="60"
        cy="60"
        r="49.5"
        stroke="#b3271d"
        strokeWidth="1"
        strokeDasharray="4 2.5"
        opacity="0.55"
      />

      {/* Curled Cloud-Flame Tail Wrapping Bottom & Left (蜷缩云尾) */}
      <path
        d="M27 56 C18 70, 25 90, 44 96 C62 102, 85 96, 94 80 C99 70, 96 57, 87 52 C83 62, 74 71, 61 73 C47 75, 35 67, 34 55 Z"
        fill="#f9eed8"
        stroke="url(#xzCinnabar)"
        strokeWidth="3"
        strokeLinejoin="round"
      />
      {/* Inner Swirl Lines of Fluffy Tail */}
      <path
        d="M32 69 C39 83, 57 89, 75 83 M43 86 C51 91, 66 91, 78 85 M85 75 C89 69, 89 61, 84 57"
        stroke="url(#xzCinnabar)"
        strokeWidth="2.1"
        strokeLinecap="round"
      />
      <circle cx="38" cy="75" r="4.5" stroke="url(#xzCinnabar)" strokeWidth="2" />

      {/* Coiled Back & Spotted Haunch (蜷缩兽身与金钱豹斑) */}
      <path
        d="M33 57 C30 41, 42 29, 59 30 C75 31, 87 42, 86 58 C85 70, 73 79, 57 78 C43 77, 35 68, 33 57 Z"
        fill="#fdf5e4"
        stroke="url(#xzCinnabar)"
        strokeWidth="3"
      />
      {/* Woodblock Dorsal Spine Spikes */}
      <path
        d="M38 38 L34 31 L43 35 M46 33 L44 25 L52 31 M55 30 L56 23 L61 30"
        stroke="url(#xzCinnabar)"
        strokeWidth="2.1"
        strokeLinejoin="round"
      />
      {/* Traditional Woodblock Stipple Spots */}
      <circle cx="45" cy="52" r="1.7" fill="#b3271d" />
      <circle cx="51" cy="57" r="1.6" fill="#b3271d" />
      <circle cx="43" cy="60" r="1.5" fill="#b3271d" />
      <circle cx="49" cy="48" r="1.4" fill="#b3271d" />

      {/* Tucked Front Paws Resting Together */}
      <path
        d="M52 74 C51 81, 58 84, 64 80 C69 84, 77 81, 75 73"
        fill="#fff8ea"
        stroke="url(#xzCinnabar)"
        strokeWidth="2.6"
        strokeLinecap="round"
      />

      {/* Head Turned Inward & Alert (回首瑞兽头颅) */}
      <path
        d="M55 47 C55 36, 65 29, 77 32 C87 35, 92 44, 88 54 C85 62, 74 66, 64 63 C57 61, 54 54, 55 47 Z"
        fill="#fff9ed"
        stroke="url(#xzCinnabar)"
        strokeWidth="2.9"
      />

      {/* Flowing Flame Mane & Beard */}
      <path
        d="M78 32 C85 26, 94 27, 96 34 C91 35, 88 38, 87 42"
        fill="#f9e6c7"
        stroke="url(#xzCinnabar)"
        strokeWidth="2.3"
        strokeLinejoin="round"
      />
      <path
        d="M64 62 C62 69, 67 74, 74 72 M69 64 C69 70, 74 73, 80 70"
        stroke="url(#xzCinnabar)"
        strokeWidth="2"
        strokeLinecap="round"
      />

      {/* Iconic Single Horn of Justice (司直独角 — 丹砂嵌金) */}
      <path
        d="M69 32 C67 21, 71 12, 77 8 C77 16, 77 24, 75 33 Z"
        fill="#c93024"
        stroke="#891a13"
        strokeWidth="2"
        strokeLinejoin="round"
      />
      <path d="M73 16 L70 12" stroke="#891a13" strokeWidth="1.8" strokeLinecap="round" />

      {/* Expressive Eye, Nose & Auspicious Whisker */}
      <circle cx="68" cy="46" r="3.4" fill="#891a13" />
      <circle cx="67" cy="45" r="1.1" fill="#fffaf0" />
      <path d="M63 40 C66 38, 71 38, 74 41" stroke="#891a13" strokeWidth="2" strokeLinecap="round" />
      <path d="M58 52 C61 50, 64 52, 62 55" stroke="#b3271d" strokeWidth="2.1" strokeLinecap="round" />
      <path
        d="M61 56 C53 58, 48 63, 50 68"
        stroke="url(#xzCinnabar)"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  );
}
