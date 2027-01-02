import React from 'react';
import { COLORS } from '../constants';

export interface HeaderBarProps {
  dayLabel: string;
  handle: string;
  series: string;
  phaseLabel: string;
  progress: number; // 0..1
}

export const HeaderBar: React.FC<HeaderBarProps> = ({
  dayLabel,
  handle,
  series,
  phaseLabel,
  progress,
}) => {
  const pct = Math.max(0, Math.min(100, progress * 100));

  return (
    <div
      style={{
        width: '100%',
        display: 'flex',
        flexDirection: 'column',
        gap: 16,
      }}
    >
      {/* Top retention progress bar */}
      <div
        style={{
          width: '100%',
          height: 6,
          borderRadius: 999,
          backgroundColor: 'rgba(148, 163, 184, 0.18)',
          position: 'relative',
        }}
      >
        <div
          style={{
            width: `${pct}%`,
            height: '100%',
            borderRadius: 999,
            background: 'linear-gradient(90deg, #38BDF8, #818CF8, #34D399)',
            position: 'relative',
          }}
        >
          {pct > 1 && (
            <span
              style={{
                position: 'absolute',
                right: -4,
                top: -2,
                width: 10,
                height: 10,
                borderRadius: '50%',
                backgroundColor: '#A7F3D0',
                boxShadow: '0 0 10px rgba(52, 211, 153, 0.9)',
              }}
            />
          )}
        </div>
      </div>

      {/* Badges row */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <span
            style={{
              padding: '8px 18px',
              borderRadius: 999,
              backgroundColor: 'rgba(56, 189, 248, 0.16)',
              border: '1.5px solid rgba(56, 189, 248, 0.5)',
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: 20,
              fontWeight: 700,
              color: COLORS.brandBlue,
              letterSpacing: '0.04em',
            }}
          >
            {dayLabel}
          </span>
          <span
            style={{
              padding: '8px 16px',
              borderRadius: 999,
              backgroundColor: COLORS.surface,
              border: `1.5px solid ${COLORS.border}`,
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: 18,
              fontWeight: 600,
              color: COLORS.textMuted,
              textTransform: 'uppercase',
              letterSpacing: '0.06em',
            }}
          >
            {phaseLabel}
          </span>
        </div>

        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 8,
            padding: '7px 14px',
            borderRadius: 999,
            backgroundColor: 'rgba(13, 17, 23, 0.72)',
            border: `1.5px solid rgba(148, 163, 184, 0.28)`,
            opacity: 0.82,
            flexShrink: 0,
            whiteSpace: 'nowrap',
            fontFamily: "'Inter', sans-serif",
            fontSize: 19,
            fontWeight: 700,
            color: COLORS.text,
          }}
        >
          <span
            style={{
              width: 8,
              height: 8,
              borderRadius: '50%',
              background: 'linear-gradient(135deg, #38BDF8, #818CF8)',
              flexShrink: 0,
            }}
          />
          <span>{handle}</span>
          <span style={{ color: COLORS.brandIndigo }}>• {series}</span>
        </div>
      </div>
    </div>
  );
};
