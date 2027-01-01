import React from 'react';
import { spring, useVideoConfig } from 'remotion';
import { COLORS, SAFE_ZONE } from '../constants';
import type { BucketSpec } from '../types';

export interface BucketViewProps {
  values: (number | string)[];
  buckets?: BucketSpec[];
  stepFrame: number;
  containerWidth?: number;
  expressionBadge?: string;
  expressionTone?: 'neutral' | 'yellow' | 'red' | 'green';
  title?: string;
  target?: number | string;
  sceneKind?: string;
}

const TONE_COLORS = {
  neutral: { bg: 'rgba(56, 189, 248, 0.14)', border: '#38BDF8', text: '#BAE6FD' },
  yellow: { bg: COLORS.yellowBg, border: COLORS.yellow, text: '#FEF08A' },
  red: { bg: COLORS.redBg, border: COLORS.red, text: '#FECACA' },
  green: { bg: COLORS.greenBg, border: COLORS.green, text: '#A7F3D0' },
};

function computeBuckets(values: (number | string)[]): BucketSpec[] {
  const counts = new Map<string, { raw: number | string; freq: number }>();
  for (const v of values) {
    const k = String(v);
    const prev = counts.get(k);
    if (prev) prev.freq += 1;
    else counts.set(k, { raw: v, freq: 1 });
  }
  const maxFreq = Math.max(1, ...Array.from(counts.values()).map((c) => c.freq));
  const out: BucketSpec[] = [];
  for (let f = 1; f <= maxFreq; f++) {
    const items: (number | string)[] = [];
    for (const c of counts.values()) {
      if (c.freq === f) items.push(c.raw);
    }
    out.push({ freq: f, items, active: false });
  }
  return out;
}

function parseK(target: number | string | undefined, badge: string | undefined): number {
  const mTarget = String(target ?? '').match(/k\s*=\s*(\d+)/i);
  if (mTarget) return Number(mTarget[1]);
  const mBadge = String(badge ?? '').match(/k\s*=\s*(\d+)/i);
  if (mBadge) return Number(mBadge[1]);
  return 2;
}

export const BucketView: React.FC<BucketViewProps> = ({
  values,
  buckets,
  stepFrame,
  containerWidth = SAFE_ZONE.CONTENT_WIDTH,
  expressionBadge,
  expressionTone = 'neutral',
  title = 'FREQ BUCKETS',
  target,
  sceneKind = 'optimal',
}) => {
  const { fps } = useVideoConfig();
  const baseBuckets =
    buckets && buckets.length > 0 ? buckets : computeBuckets(values);
  const k = parseK(target, expressionBadge);

  const badgeLower = String(expressionBadge ?? '').toLowerCase();
  const isCollecting =
    sceneKind === 'summary' ||
    badgeLower.includes('result') ||
    badgeLower.includes('collect');
  const isBucketPhase =
    isCollecting || badgeLower.includes('b[') || badgeLower.includes('bucket');

  // Walk backwards from highest frequency bucket to mark collected top-k items
  const collected: (number | string)[] = [];
  const activeFreqs = new Set<number>();
  if (isCollecting || isBucketPhase) {
    for (let i = baseBuckets.length - 1; i >= 0; i--) {
      if (collected.length >= k) break;
      const b = baseBuckets[i];
      if (b.items.length > 0) {
        activeFreqs.add(b.freq);
        for (const it of b.items) {
          if (collected.length < k) collected.push(it);
        }
        if (!isCollecting) break; // On bucket-highlight step focus top bucket first
      }
    }
  }

  const drop = spring({
    frame: stepFrame,
    fps,
    config: { damping: 18, stiffness: 250 },
  });

  const colCount = Math.max(1, baseBuckets.length);
  const gap = 22;
  const colW = Math.min(200, Math.floor((containerWidth - 110 - (colCount - 1) * gap) / colCount));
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

        <span
          style={{
            padding: '5px 15px',
            borderRadius: 999,
            backgroundColor: isCollecting ? COLORS.greenBg : 'rgba(56, 189, 248, 0.16)',
            border: `1.5px solid ${isCollecting ? COLORS.green : COLORS.brandBlue}`,
            fontFamily: "'JetBrains Mono', monospace",
            fontSize: 16,
            fontWeight: 800,
            color: isCollecting ? '#A7F3D0' : '#BAE6FD',
          }}
        >
          {isCollecting ? `Top ${k}: [${collected.join(', ')}]` : `k = ${k} ← scan right-to-left`}
        </span>
      </div>

      {/* Bucket stage */}
      <div
        style={{
          width: containerWidth,
          padding: '28px 24px 22px',
          borderRadius: 26,
          backgroundColor: 'rgba(13, 17, 23, 0.78)',
          border: `1.5px solid ${COLORS.borderStrong}`,
          boxShadow: '0 20px 50px rgba(0, 0, 0, 0.42)',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 16,
          boxSizing: 'border-box',
        }}
      >
        {/* Backwards scan direction cue */}
        {isBucketPhase && (
          <div
            style={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: 14,
              fontWeight: 700,
              color: isCollecting ? COLORS.green : COLORS.yellow,
              letterSpacing: '0.06em',
            }}
          >
            ◀── iterate buckets backward from max frequency
          </div>
        )}

        <div
          style={{
            display: 'flex',
            flexDirection: 'row',
            alignItems: 'flex-end',
            justifyContent: 'center',
            gap,
          }}
        >
          {baseBuckets.map((b) => {
            const isPicked = activeFreqs.has(b.freq) || b.active;
            const slotBorder = isPicked
              ? isCollecting
                ? COLORS.green
                : COLORS.yellow
              : 'rgba(148, 163, 184, 0.4)';
            const slotBg = isPicked
              ? isCollecting
                ? 'rgba(52, 211, 153, 0.12)'
                : 'rgba(250, 204, 21, 0.1)'
              : 'rgba(15, 23, 42, 0.7)';

            return (
              <div
                key={`bk-${b.freq}`}
                style={{
                  display: 'flex',
                  flexDirection: 'column',
                  alignItems: 'center',
                  gap: 10,
                }}
              >
                {/* U-shaped bucket container */}
                <div
                  style={{
                    width: colW,
                    minHeight: 162,
                    borderRadius: '10px 10px 20px 20px',
                    borderLeft: `4px solid ${slotBorder}`,
                    borderRight: `4px solid ${slotBorder}`,
                    borderBottom: `4px solid ${slotBorder}`,
                    borderTop: `2px dashed ${isPicked ? slotBorder : 'rgba(148, 163, 184, 0.25)'}`,
                    backgroundColor: slotBg,
                    boxShadow: isPicked
                      ? `0 0 24px ${isCollecting ? 'rgba(52,211,153,0.3)' : 'rgba(250,204,21,0.25)'}`
                      : 'none',
                    padding: 14,
                    display: 'flex',
                    flexDirection: 'column-reverse',
                    alignItems: 'center',
                    gap: 10,
                    boxSizing: 'border-box',
                  }}
                >
                  {b.items.length === 0 ? (
                    <span
                      style={{
                        fontFamily: "'JetBrains Mono', monospace",
                        fontSize: 18,
                        color: '#475569',
                      }}
                    >
                      empty
                    </span>
                  ) : (
                    b.items.map((item, idx) => (
                      <div
                        key={`bki-${b.freq}-${idx}`}
                        style={{
                          width: colW - 36,
                          height: 62,
                          borderRadius: 16,
                          backgroundColor: isPicked
                            ? isCollecting
                              ? COLORS.greenBg
                              : COLORS.yellowBg
                            : 'rgba(56, 189, 248, 0.16)',
                          border: `2.5px solid ${
                            isPicked
                              ? isCollecting
                                ? COLORS.green
                                : COLORS.yellow
                              : COLORS.brandBlue
                          }`,
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          fontFamily: "'JetBrains Mono', monospace",
                          fontSize: 30,
                          fontWeight: 800,
                          color: isPicked
                            ? isCollecting
                              ? '#A7F3D0'
                              : '#FEF08A'
                            : '#BAE6FD',
                          transform: `translateY(${(1 - Math.min(1, drop)) * -14}px)`,
                          boxSizing: 'border-box',
                        }}
                      >
                        {item}
                      </div>
                    ))
                  )}
                </div>

                {/* Frequency slot label */}
                <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2 }}>
                  <span
                    style={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: 20,
                      fontWeight: 800,
                      color: isPicked ? slotBorder : COLORS.textMuted,
                    }}
                  >
                    b[{b.freq}]
                  </span>
                  <span
                    style={{
                      fontFamily: "'JetBrains Mono', monospace",
                      fontSize: 13,
                      color: '#64748B',
                    }}
                  >
                    freq = {b.freq}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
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
