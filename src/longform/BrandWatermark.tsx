import React from 'react';
import { COLORS } from '../constants';

export interface BrandWatermarkProps {
  series?: string;
  handle?: string;
  opacity?: number;
}

/**
 * Persistent anti-reupload brand watermark badge fixed in the top-right corner
 * across every 16:9 chapter, title card, visual, complexity, and outro scene.
 */
export const BrandWatermark: React.FC<BrandWatermarkProps> = ({
  series = 'ScriptWise',
  handle = '@stackbyankaj',
  opacity = 0.72,
}) => {
  return (
    <div
      style={{
        position: 'absolute',
        top: 34,
        right: 44,
        zIndex: 50,
        opacity,
        pointerEvents: 'none',
        display: 'flex',
        alignItems: 'center',
        gap: 11,
        padding: '8px 16px 8px 10px',
        borderRadius: 999,
        backgroundColor: 'rgba(13, 17, 23, 0.78)',
        border: '1.5px solid rgba(148, 163, 184, 0.34)',
        boxShadow: '0 8px 24px rgba(0, 0, 0, 0.35)',
        backdropFilter: 'blur(6px)',
      }}
    >
      {/* Geometric S / code emblem */}
      <svg
        width={28}
        height={28}
        viewBox="0 0 32 32"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        style={{ flexShrink: 0 }}
      >
        <defs>
          <linearGradient id="sw-emblem-grad" x1="0" y1="0" x2="32" y2="32" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#38BDF8" />
            <stop offset="100%" stopColor="#818CF8" />
          </linearGradient>
        </defs>
        <rect x="1.5" y="1.5" width="29" height="29" rx="8" fill="rgba(56, 189, 248, 0.14)" stroke="url(#sw-emblem-grad)" strokeWidth="2.4" />
        {/* Stylized geometric S formed with code-chevron geometry */}
        <path
          d="M21 10.5H13.5C11.843 10.5 10.5 11.619 10.5 13C10.5 14.381 11.843 15.5 13.5 15.5H18.5C20.157 15.5 21.5 16.619 21.5 18C21.5 19.381 20.157 20.5 18.5 20.5H11"
          stroke="url(#sw-emblem-grad)"
          strokeWidth="2.8"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d="M8 13.5L5.8 16L8 18.5"
          stroke="#34D399"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <path
          d="M24 13.5L26.2 16L24 18.5"
          stroke="#34D399"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>

      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 8,
          fontFamily: "'Inter', sans-serif",
          fontSize: 18,
          fontWeight: 700,
          letterSpacing: '-0.01em',
          color: COLORS.text,
          whiteSpace: 'nowrap',
        }}
      >
        <span>{series}</span>
        <span style={{ color: COLORS.brandBlue, fontWeight: 800 }}>•</span>
        <span
          style={{
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 16,
            fontWeight: 600,
            color: '#CBD5E1',
          }}
        >
          {handle}
        </span>
      </div>
    </div>
  );
};
