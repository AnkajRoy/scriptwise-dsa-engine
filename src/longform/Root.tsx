import React from 'react';
import { Composition, staticFile } from 'remotion';
import defaultTimelineJson from './defaultTimeline.json';
import { LongformChapter } from './LongformChapter';
import type { LongformChapterTimeline } from './types';

const fallbackTimeline = defaultTimelineJson as unknown as LongformChapterTimeline;

export const LongformRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="ScriptWiseLongform"
        component={LongformChapter as unknown as React.FC<Record<string, unknown>>}
        durationInFrames={fallbackTimeline.durationInFrames}
        fps={fallbackTimeline.fps || 30}
        width={1920}
        height={1080}
        defaultProps={{
          timeline: fallbackTimeline,
        }}
        calculateMetadata={async ({ props }) => {
          const currentTimeline =
            (props.timeline as LongformChapterTimeline | undefined) ?? fallbackTimeline;
          try {
            const res = await fetch(staticFile('longform/timeline.json'));
            if (res.ok) {
              const liveTimeline = (await res.json()) as LongformChapterTimeline;
              return {
                durationInFrames: liveTimeline.durationInFrames,
                fps: liveTimeline.fps || 30,
                width: liveTimeline.width || 1920,
                height: liveTimeline.height || 1080,
                props: {
                  ...props,
                  timeline: liveTimeline,
                },
              };
            }
          } catch {
            // Fall back to bundled preview timeline
          }
          return {
            durationInFrames: currentTimeline.durationInFrames,
            fps: currentTimeline.fps || 30,
            width: currentTimeline.width || 1920,
            height: currentTimeline.height || 1080,
            props,
          };
        }}
      />
    </>
  );
};
