import React from 'react';

export type CuteStickerTone = 'amber' | 'accent' | 'danger';

interface CuteWordStickerProps {
  text: string;
  tone: CuteStickerTone;
  compact?: boolean;
  className?: string;
}

const CuteDoodleCharm: React.FC<{ text: string; tone: CuteStickerTone }> = ({ text, tone }) => {
  // Puffy rounded cute charms with white sticker halo
  if (text === '推进') {
    return (
      <svg aria-hidden="true" viewBox="0 0 16 16" className="w-3.5 h-3.5 shrink-0 overflow-visible">
        <path
          d="M2.6 8.1c-.6-.25-.62-1.1-.03-1.38l9.8-4.55c.58-.27 1.2.28.98.88l-3.6 9.85c-.22.61-1.08.64-1.36.05L6.8 9.6 2.6 8.1Z"
          fill="currentColor"
          stroke="var(--cute-stroke, #FFFFFF)"
          strokeWidth="2.2"
          strokeLinejoin="round"
          style={{ paintOrder: 'stroke fill' }}
        />
      </svg>
    );
  }

  if (text === '卡点' || text === '防坑') {
    return (
      <svg aria-hidden="true" viewBox="0 0 16 16" className="w-3.5 h-3.5 shrink-0 overflow-visible">
        <g
          fill="currentColor"
          stroke="var(--cute-stroke, #FFFFFF)"
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
          style={{ paintOrder: 'stroke fill' }}
        >
          <rect x="6.4" y="2.2" width="3.2" height="7.2" rx="1.6" />
          <circle cx="8" cy="12.4" r="1.7" />
        </g>
      </svg>
    );
  }

  if (text === '必考') {
    return (
      <svg aria-hidden="true" viewBox="0 0 16 16" className="w-3.5 h-3.5 shrink-0 overflow-visible">
        <path
          d="M8 1.9c.45 0 .85.28 1.02.7l1.08 2.62 2.83.24c.92.08 1.3 1.22.6 1.83l-2.15 1.86.65 2.77c.21.9-.76 1.6-1.55 1.12L8 11.57l-2.48 1.47c-.79.48-1.76-.22-1.55-1.12l.65-2.77L2.47 7.3c-.7-.6-.32-1.75.6-1.83l2.83-.24L6.98 2.6c.17-.42.57-.7 1.02-.7Z"
          fill="currentColor"
          stroke="var(--cute-stroke, #FFFFFF)"
          strokeWidth="2"
          strokeLinejoin="round"
          style={{ paintOrder: 'stroke fill' }}
        />
      </svg>
    );
  }

  // Default cute puffy 4-point twinkle star + mini bubble dot (for 节点 / 高频 / 准则 / 备忘)
  return (
    <svg aria-hidden="true" viewBox="0 0 16 16" className="w-3.5 h-3.5 shrink-0 overflow-visible">
      <path
        d={
          tone === 'accent'
            ? 'M8 2.1c.42 0 .78.3.88.71l.68 2.75 2.75.68c.41.1.71.46.71.88s-.3.78-.71.88l-2.75.68-.68 2.75c-.1.41-.46.71-.88.71s-.78-.3-.88-.71l-.68-2.75-2.75-.68a.9.9 0 0 1 0-1.76l2.75-.68.68-2.75c.1-.41.46-.71.88-.71Z'
            : 'M7.6 2.2c.38 0 .71.26.82.63l.64 2.38 2.38.64a.85.85 0 0 1 0 1.64l-2.38.64-.64 2.38a.85.85 0 0 1-1.64 0l-.64-2.38-2.38-.64a.85.85 0 0 1 0-1.64l2.38-.64.64-2.38c.11-.37.44-.63.82-.63Z'
        }
        fill="currentColor"
        stroke="var(--cute-stroke, #FFFFFF)"
        strokeWidth="2.1"
        strokeLinejoin="round"
        style={{ paintOrder: 'stroke fill' }}
      />
      <circle cx="13" cy="3.2" r="1.15" fill="currentColor" opacity="0.85" />
    </svg>
  );
};

export const CuteWordSticker: React.FC<CuteWordStickerProps> = ({
  text,
  tone,
  compact = false,
  className = '',
}) => {
  const chars = Array.from(text);
  return (
    <span
      className={`dt-cute-badge dt-cute-badge--${tone} ${
        compact ? 'dt-cute-badge--compact' : ''
      } shrink-0 ${className}`}
    >
      <CuteDoodleCharm text={text} tone={tone} />
      <span className="dt-cute-badge__word">
        {chars.map((ch, i) => (
          <span key={i} className={`dt-cute-badge__char dt-cute-badge__char--${i % 3}`}>
            {ch}
          </span>
        ))}
      </span>
    </span>
  );
};
