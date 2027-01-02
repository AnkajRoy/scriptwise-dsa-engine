import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { CELL_STYLE_MAP, COLORS, SAFE_ZONE } from '../constants';
import type { CellState, PairedArrayRow, PointerSpec } from '../types';

export interface DualArrayViewProps {
  rows: PairedArrayRow[];
  cellStates?: Record<string, CellState>;
  pointers?: PointerSpec[];
  stepFrame: number;
  containerWidth?: number;
  expressionBadge?: string;
  expressionTone?: 'neutral' | 'yellow' | 'red' | 'green';
  title?: string;
  sceneKind?: string;
}

const TONE_COLORS = {
  neutral: { bg: 'rgba(56, 189, 248, 0.14)', border: '#38BDF8', text: '#BAE6FD' },
  yellow: { bg: COLORS.yellowBg, border: COLORS.yellow, text: '#FEF08A' },
  red: { bg: COLORS.redBg, border: COLORS.red, text: '#FECACA' },
  green: { bg: COLORS.greenBg, border: COLORS.green, text: '#A7F3D0' },
};

const ROW_THEME: Record<string, { badgeBg: string; border: string; text: string }> = {
  cyan: { badgeBg: 'rgba(34, 211, 238, 0.16)', border: '#22D3EE', text: '#A5F3FC' },
  amber: { badgeBg: 'rgba(251, 191, 36, 0.16)', border: '#FBBF24', text: '#FDE68A' },
  green: { badgeBg: COLORS.greenBg, border: COLORS.green, text: '#A7F3D0' },
  red: { badgeBg: COLORS.redBg, border: COLORS.red, text: '#FECACA' },
  default: { badgeBg: 'rgba(148, 163, 184, 0.14)', border: COLORS.borderStrong, text: COLORS.text },
};

export const DualArrayView: React.FC<DualArrayViewProps> = ({
  rows,
  cellStates = {},
  pointers = [],
  stepFrame,
  containerWidth = SAFE_ZONE.CONTENT_WIDTH,
  expressionBadge,
  expressionTone = 'neutral',
  title = 'PAIRED ARRAYS',
  sceneKind = 'optimal',
}) => {
  const { fps } = useVideoConfig();
  const pulse = spring({
    frame: stepFrame,
    fps,
    config: { damping: 20, stiffness: 280 },
  });

  const colCount = Math.max(1, ...rows.map((r) => r.values.length));
  const labelColW = 148;
  const gap = 12;
  const gridAvailW = containerWidth - 52 - labelColW - 18;
  const cellW = Math.min(118, Math.max(66, Math.floor((gridAvailW - gap * (colCount - 1)) / colCount)));
  const cellH = 68;

  // Header summary badge (e.g. sum(gas)=15 vs sum(cost)=15)
  const gasRow = rows.find((r) => r.label.toLowerCase().includes('gas'));
  const costRow = rows.find((r) => r.label.toLowerCase().includes('cost'));
  let summaryPill: string | null = null;
  if (gasRow && costRow) {
    const gSum = gasRow.values.reduce<number>((a, b) => a + (Number(b) || 0), 0);
    const cSum = costRow.values.reduce<number>((a, b) => a + (Number(b) || 0), 0);
    summaryPill = `Σgas=${gSum} vs Σcost=${cSum}`;
  }

  const badgeStyle = TONE_COLORS[expressionTone] ?? TONE_COLORS.neutral;

  return (
    <div
      style={{
        width: containerWidth,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
      }}
    >
      {/* Header row */}
      <div
        style={{
          width: '100%',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: 12,
          paddingInline: 6,
        }}
      >
        <span
          style={{
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 20,
            fontWeight: 600,
            color: COLORS.textMuted,
            letterSpacing: '0.1em',
          }}
        >
          {title}
        </span>

        {summaryPill && (
          <span
            style={{
              padding: '6px 16px',
              borderRadius: 999,
              backgroundColor: 'rgba(34, 211, 238, 0.14)',
              border: '1.5px solid #22D3EE',
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: 17,
              fontWeight: 800,
              color: '#A5F3FC',
            }}
          >
            {summaryPill}
          </span>
        )}
      </div>

      {/* Multi-row matrix card */}
      <div
        style={{
          width: containerWidth,
          padding: '22px 24px 20px',
          borderRadius: 26,
          backgroundColor: 'rgba(13, 17, 23, 0.82)',
          border: `1.5px solid ${COLORS.borderStrong}`,
          boxShadow: '0 20px 50px rgba(0, 0, 0, 0.42)',
          display: 'flex',
          flexDirection: 'column',
          gap: 14,
          boxSizing: 'border-box',
        }}
      >
        {/* Station index header aligned with cells */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 18 }}>
          <div style={{ width: labelColW, flexShrink: 0 }} />
          <div style={{ display: 'flex', gap }}>
            {Array.from({ length: colCount }).map((_, idx) => (
              <div
                key={`hdr-i-${idx}`}
                style={{
                  width: cellW,
                  textAlign: 'center',
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: 15,
                  fontWeight: 700,
                  color: '#64748B',
                }}
              >
                i={idx}
              </div>
            ))}
          </div>
        </div>

        {/* Labeled rows: gas, cost, diff */}
        {rows.map((row, rIdx) => {
          const isDiffRow = row.label.toLowerCase().includes('diff');
          const baseTheme = ROW_THEME[row.tone ?? 'default'] ?? ROW_THEME.default;
          const isHookDiff = isDiffRow && sceneKind === 'hook';

          return (
            <div
              key={`row-${row.label}-${rIdx}`}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 18,
                paddingTop: isDiffRow ? 10 : 0,
                borderTop: isDiffRow ? '1.5px dashed rgba(148, 163, 184, 0.3)' : 'none',
              }}
            >
              {/* Row label pill */}
              <div
                style={{
                  width: labelColW,
                  flexShrink: 0,
                  padding: '10px 12px',
                  borderRadius: 14,
                  backgroundColor: baseTheme.badgeBg,
                  border: `2px solid ${baseTheme.border}`,
                  fontFamily: "'JetBrains Mono', monospace",
                  fontSize: 18,
                  fontWeight: 800,
                  color: baseTheme.text,
                  textAlign: 'center',
                  boxSizing: 'border-box',
                }}
              >
                {row.label}
              </div>

              {/* Row cells */}
              <div style={{ display: 'flex', gap }}>
                {row.values.map((val, cIdx) => {
                  const numVal = Number(val);
                  const stepState = cellStates[String(cIdx)];
                  const isActivePtr = pointers.some((p) => p.index === cIdx);

                  let bg = baseTheme.badgeBg;
                  let border = baseTheme.border;
                  let textCol = baseTheme.text;
                  let glow = 'none';
                  let formatted = String(val);

                  if (isDiffRow) {
                    if (!Number.isNaN(numVal)) {
                      formatted = numVal > 0 ? `+${numVal}` : `${numVal}`;
                    }
                    if (stepState && stepState !== 'default') {
                      const pal = CELL_STYLE_MAP[stepState] ?? CELL_STYLE_MAP.default;
                      bg = pal.bg;
                      border = pal.border;
                      textCol = pal.text;
                      glow = pal.glow;
                    } else if (!Number.isNaN(numVal)) {
                      if (numVal < 0) {
                        bg = COLORS.redBg;
                        border = COLORS.red;
                        textCol = '#FECACA';
                      } else if (numVal > 0) {
                        bg = COLORS.greenBg;
                        border = COLORS.green;
                        textCol = '#A7F3D0';
                      }
                    }
                  } else if (isActivePtr && stepState !== 'dim') {
                    glow = `0 0 18px ${baseTheme.border}55`;
                  }

                  const scale =
                    isDiffRow && isActivePtr ? 1 + 0.05 * Math.min(1, pulse) : 1;

                  return (
                    <div
                      key={`rc-${rIdx}-${cIdx}`}
                      style={{
                        width: cellW,
                        height: cellH,
                        borderRadius: 16,
                        backgroundColor: bg,
                        border: `3px solid ${border}`,
                        boxShadow: glow,
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: 28,
                        fontWeight: 800,
                        color: textCol,
                        opacity: isHookDiff ? 0.72 : isDiffRow && stepState === 'dim' ? 0.52 : 1,
                        transform: `scale(${scale})`,
                        boxSizing: 'border-box',
                      }}
                    >
                      {formatted}
                    </div>
                  );
                })}
              </div>
            </div>
          );
        })}

        {/* Active pointer pills aligned below diff row */}
        {pointers.length > 0 && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 18, minHeight: 30 }}>
            <div style={{ width: labelColW, flexShrink: 0 }} />
            <div style={{ display: 'flex', gap }}>
              {Array.from({ length: colCount }).map((_, cIdx) => {
                const ptrsHere = pointers.filter((p) => p.index === cIdx);
                return (
                  <div
                    key={`ptr-${cIdx}`}
                    style={{
                      width: cellW,
                      display: 'flex',
                      flexDirection: 'column',
                      alignItems: 'center',
                      gap: 4,
                    }}
                  >
                    {ptrsHere.map((p) => (
                      <span
                        key={`${p.id}-${p.label}`}
                        style={{
                          padding: '3px 10px',
                          borderRadius: 999,
                          backgroundColor: `${p.color ?? COLORS.yellow}26`,
                          border: `1.5px solid ${p.color ?? COLORS.yellow}`,
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: 13,
                          fontWeight: 800,
                          color: p.color ?? COLORS.yellow,
                          whiteSpace: 'nowrap',
                        }}
                      >
                        ▲ {p.label}
                      </span>
                    ))}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {/* Expression badge */}
      {expressionBadge && (
        <div
          style={{
            marginTop: 18,
            padding: '12px 26px',
            borderRadius: 16,
            backgroundColor: badgeStyle.bg,
            border: `2px solid ${badgeStyle.border}`,
            color: badgeStyle.text,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 26,
            fontWeight: 700,
            opacity: 1,
            textAlign: 'center',
            boxShadow: '0 8px 24px rgba(0, 0, 0, 0.35)',
          }}
        >
          {expressionBadge}
        </div>
      )}
    </div>
  );
};
