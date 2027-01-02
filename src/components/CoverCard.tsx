import React from 'react';
import { AbsoluteFill } from 'remotion';
import { loadFont as loadInter } from '@remotion/google-fonts/Inter';
import { loadFont as loadJetBrainsMono } from '@remotion/google-fonts/JetBrainsMono';
import type { TimelineData } from '../types';

loadInter('normal', {
  weights: ['600', '700', '800', '900'],
  subsets: ['latin'],
});

loadJetBrainsMono('normal', {
  weights: ['600', '700', '800'],
  subsets: ['latin'],
});

export type CoverTopicKey =
  | 'ARRAYS'
  | 'LINKED LIST'
  | 'TREES'
  | 'GRAPHS'
  | 'HEAP'
  | 'DP'
  | 'GREEDY'
  | 'INTERVALS'
  | 'STACK';

export interface CoverTopicStyle {
  key: CoverTopicKey;
  accent: string;
  accentSoft: string;
  glow: string;
  icon: string;
}

export const COVER_TOPIC_STYLES: Record<CoverTopicKey, CoverTopicStyle> = {
  ARRAYS: {
    key: 'ARRAYS',
    accent: '#22D3EE',
    accentSoft: 'rgba(34, 211, 238, 0.18)',
    glow: 'rgba(34, 211, 238, 0.34)',
    icon: '[ ]',
  },
  'LINKED LIST': {
    key: 'LINKED LIST',
    accent: '#34D399',
    accentSoft: 'rgba(52, 211, 153, 0.18)',
    glow: 'rgba(52, 211, 153, 0.34)',
    icon: '●→●',
  },
  TREES: {
    key: 'TREES',
    accent: '#FBBF24',
    accentSoft: 'rgba(251, 191, 36, 0.18)',
    glow: 'rgba(251, 191, 36, 0.34)',
    icon: '╱╲',
  },
  GRAPHS: {
    key: 'GRAPHS',
    accent: '#C084FC',
    accentSoft: 'rgba(192, 132, 252, 0.18)',
    glow: 'rgba(192, 132, 252, 0.34)',
    icon: '◈—◈',
  },
  HEAP: {
    key: 'HEAP',
    accent: '#818CF8',
    accentSoft: 'rgba(129, 140, 248, 0.2)',
    glow: 'rgba(129, 140, 248, 0.36)',
    icon: '▲',
  },
  DP: {
    key: 'DP',
    accent: '#FB7185',
    accentSoft: 'rgba(251, 113, 133, 0.18)',
    glow: 'rgba(251, 113, 133, 0.34)',
    icon: 'dp[]',
  },
  GREEDY: {
    key: 'GREEDY',
    accent: '#FB923C',
    accentSoft: 'rgba(251, 146, 60, 0.2)',
    glow: 'rgba(251, 146, 60, 0.36)',
    icon: '⚡',
  },
  INTERVALS: {
    key: 'INTERVALS',
    accent: '#FACC15',
    accentSoft: 'rgba(250, 204, 21, 0.18)',
    glow: 'rgba(250, 204, 21, 0.32)',
    icon: '━═━',
  },
  STACK: {
    key: 'STACK',
    accent: '#38BDF8',
    accentSoft: 'rgba(56, 189, 248, 0.18)',
    glow: 'rgba(56, 189, 248, 0.34)',
    icon: '≡',
  },
};

export interface CoverMetadata {
  topic: CoverTopicStyle;
  leetcodeTag: string | null;
  line1Words: string[];
  line2Words: string[];
  highlightWord: string;
  subtitle: string;
  trickPill: string;
  handle: string;
  series: string;
}

export function resolveCoverTopic(
  episode: Pick<TimelineData['episode'], 'id' | 'title' | 'subtitle' | 'visualType'>
): CoverTopicStyle {
  const hay = `${episode.id} ${episode.title} ${episode.subtitle} ${episode.visualType ?? ''}`.toLowerCase();

  if (
    hay.includes('greedy') ||
    hay.includes('jump_game') ||
    hay.includes('jump game') ||
    hay.includes('gas_station') ||
    hay.includes('gas station') ||
    hay.includes('candy') ||
    hay.includes('lemonade') ||
    hay.includes('assign cookies')
  ) {
    return COVER_TOPIC_STYLES.GREEDY;
  }
  if (hay.includes('interval') || hay.includes('meeting room')) {
    return COVER_TOPIC_STYLES.INTERVALS;
  }
  if (
    hay.includes('island') ||
    hay.includes('graph') ||
    hay.includes('grid_graph') ||
    hay.includes('flood') ||
    hay.includes('dijkstra') ||
    hay.includes('topological') ||
    hay.includes('course schedule')
  ) {
    return COVER_TOPIC_STYLES.GRAPHS;
  }
  if (
    hay.includes('tree') ||
    hay.includes('bst') ||
    hay.includes('max_depth') ||
    hay.includes('max depth') ||
    hay.includes('level_order') ||
    hay.includes('level order') ||
    hay.includes('trie')
  ) {
    return COVER_TOPIC_STYLES.TREES;
  }
  if (
    hay.includes('heap') ||
    hay.includes('kth_largest') ||
    hay.includes('kth largest') ||
    hay.includes('priority queue') ||
    hay.includes('priority_queue')
  ) {
    return COVER_TOPIC_STYLES.HEAP;
  }
  if (
    hay.includes('linked_list') ||
    hay.includes('linked list') ||
    hay.includes('cycle_detection') ||
    hay.includes('cycle detection') ||
    hay.includes('merge_two_sorted') ||
    hay.includes('merge two sorted')
  ) {
    return COVER_TOPIC_STYLES['LINKED LIST'];
  }
  if (
    !hay.includes('kadane') &&
    (hay.includes('climbing_stairs') ||
      hay.includes('climbing stairs') ||
      hay.includes('house_robber') ||
      hay.includes('house robber') ||
      hay.includes('coin_change') ||
      hay.includes('coin change') ||
      hay.includes('increasing_subsequence') ||
      hay.includes('increasing subsequence') ||
      hay.includes('knapsack') ||
      /\bdp\b/.test(hay) ||
      /\blis\b/.test(hay))
  ) {
    return COVER_TOPIC_STYLES.DP;
  }
  if (
    hay.includes('stack') ||
    hay.includes('parenthes') ||
    hay.includes('daily_temp') ||
    hay.includes('daily temp') ||
    hay.includes('histogram')
  ) {
    return COVER_TOPIC_STYLES.STACK;
  }
  return COVER_TOPIC_STYLES.ARRAYS;
}

export function cleanCoverHeadline(rawTitle: string): string {
  let t = String(rawTitle || 'DSA Trick').trim();
  // Strip any "Day X/30:" or "Day X of 30 -" prefix so IG covers always show the hook/problem
  t = t.replace(/^day\s*\d+\s*(?:\/\s*\d+|of\s+\d+)?\s*[:\-•|]?\s*/i, '');
  // Strip trailing parenthetical fluff like "(Finale!)" or "(1D DP)"
  t = t.replace(/\s*\([^)]*\)\s*$/g, '').trim();
  return t || 'DSA Pattern';
}

export function splitHeadlineIntoTwoLines(headline: string): {
  line1Words: string[];
  line2Words: string[];
  highlightWord: string;
} {
  const words = headline.split(/\s+/).filter(Boolean);
  if (words.length <= 1) {
    return {
      line1Words: words,
      line2Words: [],
      highlightWord: words[0] ?? '',
    };
  }
  if (words.length === 2) {
    return {
      line1Words: [words[0]],
      line2Words: [words[1]],
      highlightWord: words[1],
    };
  }
  // Balance line lengths by character count
  let bestSplit = Math.ceil(words.length / 2);
  let bestDiff = Infinity;
  for (let i = 1; i < words.length; i++) {
    const l1 = words.slice(0, i).join(' ').length;
    const l2 = words.slice(i).join(' ').length;
    const diff = Math.abs(l1 - l2);
    if (diff < bestDiff) {
      bestDiff = diff;
      bestSplit = i;
    }
  }
  const line1Words = words.slice(0, bestSplit);
  const line2Words = words.slice(bestSplit);
  // Highlight the punchiest content word on line 2 (last non-stopword)
  const stopWords = new Set(['of', 'the', 'a', 'an', 'in', 'to', 'and', 'or', 'for', 'with']);
  let highlightWord = line2Words[line2Words.length - 1] ?? line1Words[line1Words.length - 1];
  for (let i = line2Words.length - 1; i >= 0; i--) {
    const clean = line2Words[i].toLowerCase().replace(/[^a-z0-9]/g, '');
    if (clean.length >= 2 && !stopWords.has(clean)) {
      highlightWord = line2Words[i];
      break;
    }
  }
  return { line1Words, line2Words, highlightWord };
}

function extractLeetCodeTag(episode: TimelineData['episode']): string | null {
  const text = `${episode.title} ${episode.subtitle}`;
  const m = text.match(/(?:leetcode|lc)\s*#?\s*(\d+)/i);
  if (m) return `LC #${m[1]}`;
  return null;
}

function extractTrickPill(timeline: TimelineData): string {
  const sub = String(timeline.episode.subtitle || '');
  // Check complexity race optimal bar first
  const compStep = (timeline.steps || []).find((s) => s.complexity?.bars?.length);
  if (compStep?.complexity?.bars) {
    const optBar =
      compStep.complexity.bars.find((b) => b.tone === 'green') ||
      compStep.complexity.bars[compStep.complexity.bars.length - 1];
    const notation = optBar?.notation || optBar?.value;
    if (notation && notation.length <= 22) {
      return `${notation.replace(/\s*time/i, '').trim()} Trick`;
    }
  }
  // Check subtitle for Big-O
  const bigOMatch = sub.match(/O\([^)]+\)/i);
  if (bigOMatch) return `${bigOMatch[0]} Trick`;
  // Check summary badge
  const summaryStep = (timeline.steps || []).find((s) => s.scene === 'summary');
  const sumBadge = String(summaryStep?.expressionBadge || '');
  const sumBigO = sumBadge.match(/O\([^)]+\)/i);
  if (sumBigO) return `${sumBigO[0]} Trick`;
  return 'O(n) Trick';
}

function buildCoverSubtitle(timeline: TimelineData, topicKey: CoverTopicKey): string {
  const sub = String(timeline.episode.subtitle || '').trim();
  const stripped = sub
    .replace(/\s*[•|·\-]\s*(?:leetcode|lc)\s*#?\s*\d+/gi, '')
    .replace(/(?:leetcode|lc)\s*#?\s*\d+\s*[•|·\-]?/gi, '')
    .trim();
  const repeatsTopic =
    stripped.toLowerCase() === topicKey.toLowerCase() ||
    stripped.toLowerCase() === topicKey.toLowerCase().replace(/s$/, '');
  if (stripped && !repeatsTopic && stripped.length >= 6 && stripped.length <= 54) {
    return stripped;
  }
  const hookCaption = String(timeline.steps?.[0]?.caption || '').trim();
  if (hookCaption && hookCaption.length <= 58) return hookCaption;
  return 'Master the optimal pattern in 45 sec';
}

export function resolveCoverMetadata(timeline: TimelineData): CoverMetadata {
  const ep = timeline.episode;
  const topic = resolveCoverTopic(ep);
  const leetcodeTag = extractLeetCodeTag(ep);
  const cleanTitle = cleanCoverHeadline(ep.title);
  const { line1Words, line2Words, highlightWord } = splitHeadlineIntoTwoLines(cleanTitle);
  const subtitle = buildCoverSubtitle(timeline, topic.key);
  const trickPill = extractTrickPill(timeline);

  return {
    topic,
    leetcodeTag,
    line1Words,
    line2Words,
    highlightWord,
    subtitle,
    trickPill,
    handle: ep.handle || '@stackbyankaj',
    series: ep.series || 'ScriptWise',
  };
}

export interface CoverCardProps {
  timeline: TimelineData;
}

/**
 * 1080x1920 static high-contrast cover card for Instagram Reels & YouTube Shorts.
 * All critical elements stay strictly inside Instagram's centered 4:5 profile grid
 * crop (1080x1350 -> top/bottom 285px margins, left/right 64px margins).
 * Strictly zero fade-in opacity so frame 0 is always 100% crisp and readable.
 */
export const CoverCard: React.FC<CoverCardProps> = ({ timeline }) => {
  const meta = resolveCoverMetadata(timeline);
  const { topic } = meta;

  const totalChars =
    meta.line1Words.join(' ').length + meta.line2Words.join(' ').length;
  const headlineSize = totalChars <= 16 ? 108 : totalChars <= 24 ? 98 : 88;

  const renderWord = (word: string, idx: number, isLine2: boolean) => {
    const isHighlight = isLine2
      ? word === meta.highlightWord
      : meta.line2Words.length === 0 && word === meta.highlightWord;
    return (
      <span
        key={`${isLine2 ? 'l2' : 'l1'}-${idx}-${word}`}
        style={{
          color: isHighlight ? topic.accent : '#FFFFFF',
          textShadow: isHighlight
            ? `0 0 36px ${topic.glow}, 0 6px 24px rgba(0, 0, 0, 0.55)`
            : '0 6px 24px rgba(0, 0, 0, 0.55)',
        }}
      >
        {word}
      </span>
    );
  };

  return (
    <AbsoluteFill
      style={{
        width: 1080,
        height: 1920,
        // Solid opaque navy base guarantees zero PNG alpha bleed-through when baked onto MP4 frames 0..2
        backgroundColor: '#081022',
        background: `radial-gradient(circle at 50% 24%, ${topic.glow} 0%, rgba(15, 29, 64, 0.85) 38%, #0B152C 74%, #081022 100%)`,
        fontFamily: "'Inter', sans-serif",
        opacity: 1,
        overflow: 'hidden',
      }}
    >
      {/* Crisp subtle geometric grid across full 9:16 canvas */}
      <AbsoluteFill
        style={{
          backgroundImage:
            'linear-gradient(to right, rgba(226,232,240,0.07) 1.5px, transparent 1.5px), linear-gradient(to bottom, rgba(226,232,240,0.07) 1.5px, transparent 1.5px)',
          backgroundSize: '72px 72px',
          opacity: 1,
        }}
      />

      {/* Glowing top & bottom rim accents */}
      <div
        style={{
          position: 'absolute',
          top: 0,
          left: 0,
          right: 0,
          height: 12,
          background: `linear-gradient(90deg, transparent, ${topic.accent}, transparent)`,
          boxShadow: `0 0 36px ${topic.accent}`,
        }}
      />
      <div
        style={{
          position: 'absolute',
          bottom: 0,
          left: 0,
          right: 0,
          height: 12,
          background: `linear-gradient(90deg, transparent, ${topic.accent}, transparent)`,
          boxShadow: `0 0 36px ${topic.accent}`,
        }}
      />

      {/* Centered 4:5 Instagram profile grid safe zone (1080x1350: top 285px, bottom 285px) */}
      <div
        style={{
          position: 'absolute',
          top: 285,
          bottom: 285,
          left: 64,
          right: 64,
          borderRadius: 42,
          border: `3px solid ${topic.accent}66`,
          backgroundColor: '#0B142A',
          background:
            'linear-gradient(180deg, rgba(16, 29, 60, 0.92) 0%, rgba(11, 20, 42, 0.96) 100%)',
          boxShadow: `0 0 60px ${topic.glow}, inset 0 0 40px rgba(255,255,255,0.04)`,
          padding: '68px 56px 56px',
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          justifyContent: 'space-between',
          textAlign: 'center',
          boxSizing: 'border-box',
          opacity: 1,
        }}
      >
        {/* Top row: color-coded topic badge + short LeetCode tag */}
        <div
          style={{
            display: 'flex',
            flexDirection: 'row',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 18,
            flexWrap: 'wrap',
          }}
        >
          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 14,
              padding: '16px 32px',
              borderRadius: 999,
              backgroundColor: topic.accentSoft,
              border: `3.5px solid ${topic.accent}`,
              boxShadow: `0 0 28px ${topic.glow}`,
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: 32,
              fontWeight: 800,
              color: topic.accent,
              letterSpacing: '0.09em',
            }}
          >
            <span>{topic.icon}</span>
            <span>{topic.key}</span>
          </div>

          {meta.leetcodeTag && (
            <div
              style={{
                padding: '16px 26px',
                borderRadius: 999,
                backgroundColor: 'rgba(248, 250, 252, 0.12)',
                border: '3px solid rgba(248, 250, 252, 0.42)',
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: 30,
                fontWeight: 800,
                color: '#F8FAFC',
                letterSpacing: '0.05em',
              }}
            >
              {meta.leetcodeTag}
            </div>
          )}
        </div>

        {/* Center hero: massive bold 2-line headline + punchy 1-line subtitle */}
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: 34,
            width: '100%',
          }}
        >
          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              alignItems: 'center',
              gap: 10,
              fontFamily: "'Inter', sans-serif",
              fontSize: headlineSize,
              fontWeight: 900,
              lineHeight: 1.06,
              letterSpacing: '-0.035em',
            }}
          >
            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                justifyContent: 'center',
                columnGap: 24,
              }}
            >
              {meta.line1Words.map((w, i) => renderWord(w, i, false))}
            </div>
            {meta.line2Words.length > 0 && (
              <div
                style={{
                  display: 'flex',
                  flexWrap: 'wrap',
                  justifyContent: 'center',
                  columnGap: 24,
                }}
              >
                {meta.line2Words.map((w, i) => renderWord(w, i, true))}
              </div>
            )}
          </div>

          {/* Crisp accent divider */}
          <div
            style={{
              width: 180,
              height: 8,
              borderRadius: 999,
              backgroundColor: topic.accent,
              boxShadow: `0 0 22px ${topic.accent}`,
            }}
          />

          {/* Short punchy 1-line subtitle */}
          <div
            style={{
              fontFamily: "'Inter', sans-serif",
              fontSize: 40,
              fontWeight: 700,
              color: '#E2E8F0',
              lineHeight: 1.28,
              maxWidth: 780,
            }}
          >
            {meta.subtitle}
          </div>
        </div>

        {/* Bottom safe-zone row: complexity trick pill + subtle brand handle */}
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            gap: 28,
            width: '100%',
          }}
        >
          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 14,
              padding: '16px 36px',
              borderRadius: 20,
              backgroundColor: 'rgba(15, 23, 42, 0.9)',
              border: `3px solid ${topic.accent}`,
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: 32,
              fontWeight: 800,
              color: '#FFFFFF',
              letterSpacing: '0.03em',
            }}
          >
            <span
              style={{
                width: 14,
                height: 14,
                borderRadius: '50%',
                backgroundColor: topic.accent,
                boxShadow: `0 0 12px ${topic.accent}`,
              }}
            />
            <span>{meta.trickPill}</span>
          </div>

          <div
            style={{
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: 28,
              fontWeight: 700,
              color: '#CBD5E1',
              letterSpacing: '0.05em',
            }}
          >
            {meta.handle}
            <span style={{ color: topic.accent }}> • {meta.series}</span>
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};
