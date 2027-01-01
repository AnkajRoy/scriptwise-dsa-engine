import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { COLORS } from '../constants';

export interface StackViewProps {
  items: (number | string)[];
  action?: 'push' | 'pop' | 'idle' | (string & {});
  actionItem?: number | string;
  label?: string;
  stepFrame: number;
  width?: number;
  maxVisible?: number;
}

/**
 * Animated vertical Stack container (LIFO) for stack / monotonic-stack episodes.
 * Animates pushed items sliding into the top and popped items sliding/fading out
 * with a crisp PUSH (green) or POP (red/orange) badge.
 */
export const StackView: React.FC<StackViewProps> = ({
  items,
  action = 'idle',
  actionItem,
  label = 'STACK',
  stepFrame,
  width = 260,
  maxVisible = 5,
}) => {
  const { fps } = useVideoConfig();

  const normalizedAction = String(action || 'idle').toLowerCase();
  const isPush = normalizedAction === 'push';
  const isPop = normalizedAction === 'pop';

  // Snappy 180-220ms spring animation
  const actionProg = spring({
    frame: stepFrame,
    fps,
    config: { damping: 18, stiffness: 280 },
  });

  const visibleItems = items.slice(-maxVisible);
  // Render top-of-stack at the top visually
  const displayFromTop = [...visibleItems].reverse();

  const badgeColor = isPush ? COLORS.green : isPop ? '#FB923C' : COLORS.brandBlue;
  const badgeBg = isPush
    ? COLORS.greenBg
    : isPop
      ? 'rgba(251, 146, 60, 0.18)'
      : 'rgba(56, 189, 248, 0.14)';
  const badgeText = isPush ? 'PUSH ↑' : isPop ? 'POP ↓' : 'LIFO';

  const popGhostLabel =
    isPop && actionItem !== undefined ? String(actionItem) : null;

  return (
    <div
      style={{
        width,
        flexShrink: 0,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        padding: '18px 18px 20px',
        borderRadius: 24,
        backgroundColor: COLORS.surface,
        border: `1.5px solid ${COLORS.borderStrong}`,
        boxShadow: '0 20px 50px rgba(0, 0, 0, 0.45)',
        boxSizing: 'border-box',
      }}
    >
      {/* Header row */}
      <div
        style={{
          width: '100%',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 8,
          marginBottom: 14,
        }}
      >
        <span
          style={{
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 17,
            fontWeight: 700,
            color: COLORS.textMuted,
            letterSpacing: '0.08em',
            textTransform: 'uppercase',
            whiteSpace: 'nowrap',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
          }}
        >
          {label}
        </span>

        <span
          style={{
            padding: '4px 10px',
            borderRadius: 999,
            backgroundColor: badgeBg,
            border: `1.5px solid ${badgeColor}`,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 14,
            fontWeight: 800,
            color: badgeColor,
            whiteSpace: 'nowrap',
            flexShrink: 0,
          }}
        >
          {badgeText}
        </span>
      </div>

      {/* Animated popped ghost item sliding upward inside a clipped slot below header */}
      {popGhostLabel !== null && (
        <div
          style={{
            width: '100%',
            height: 50,
            marginBottom: 8,
            overflow: 'hidden',
            display: 'flex',
            alignItems: 'flex-end',
            justifyContent: 'center',
          }}
        >
          <div
            style={{
              width: '100%',
              height: 44,
              borderRadius: 12,
              backgroundColor: 'rgba(248, 113, 113, 0.24)',
              border: '2px dashed #F87171',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: 22,
              fontWeight: 800,
              color: '#FECACA',
              transform: `translateY(${-actionProg * 6}px) scale(${1 - actionProg * 0.06})`,
              opacity: Math.max(0.25, 1 - actionProg * 0.72),
            }}
          >
            {popGhostLabel}
          </div>
        </div>
      )}

      {/* U-shaped open-top Stack container */}
      <div
        style={{
          width: '100%',
          minHeight: 248,
          padding: '10px 10px 12px',
          borderLeft: `3.5px solid ${COLORS.borderStrong}`,
          borderRight: `3.5px solid ${COLORS.borderStrong}`,
          borderBottom: `3.5px solid ${COLORS.brandBlue}`,
          borderRadius: '0 0 18px 18px',
          backgroundColor: '#0A0F1A',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'flex-end',
          gap: 10,
          boxSizing: 'border-box',
        }}
      >
        {displayFromTop.length === 0 ? (
          <div
            style={{
              width: '100%',
              paddingBlock: 28,
              textAlign: 'center',
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: 17,
              color: COLORS.textDim,
              fontWeight: 600,
            }}
          >
            [ empty ]
          </div>
        ) : (
          displayFromTop.map((val, revIdx) => {
            const isTop = revIdx === 0;
            const slideY = isTop && isPush ? (1 - actionProg) * -42 : 0;
            const topScale = isTop && isPush ? 0.94 + 0.06 * actionProg : 1;
            const borderColor = isTop
              ? isPush
                ? COLORS.green
                : isPop
                  ? '#FB923C'
                  : COLORS.yellow
              : 'rgba(56, 189, 248, 0.45)';
            const bgColor = isTop
              ? isPush
                ? COLORS.greenBg
                : isPop
                  ? 'rgba(251, 146, 60, 0.16)'
                  : COLORS.yellowBg
              : 'rgba(56, 189, 248, 0.11)';
            const textColor = isTop
              ? isPush
                ? '#A7F3D0'
                : isPop
                  ? '#FED7AA'
                  : '#FEF08A'
              : COLORS.text;

            return (
              <div
                key={`stack-${revIdx}-${val}`}
                style={{
                  width: '100%',
                  height: 52,
                  borderRadius: 12,
                  backgroundColor: bgColor,
                  border: `2px solid ${borderColor}`,
                  boxShadow: isTop ? `0 0 18px ${borderColor}44` : 'none',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  paddingInline: 14,
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: 22,
                  fontWeight: 700,
                  color: textColor,
                  transform: `translateY(${slideY}px) scale(${topScale})`,
                  boxSizing: 'border-box',
                }}
              >
                <span style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {val}
                </span>
                {isTop && (
                  <span
                    style={{
                      fontSize: 12,
                      fontWeight: 800,
                      letterSpacing: '0.06em',
                      opacity: 0.9,
                      flexShrink: 0,
                    }}
                  >
                    TOP
                  </span>
                )}
              </div>
            );
          })
        )}
      </div>

      {/* Size readout */}
      <div
        style={{
          marginTop: 10,
          fontFamily: "'JetBrains Mono', monospace",
          fontSize: 15,
          fontWeight: 600,
          color: COLORS.textDim,
        }}
      >
        size = {items.length}
        {items.length > maxVisible ? ` (showing top ${maxVisible})` : ''}
      </div>
    </div>
  );
};
