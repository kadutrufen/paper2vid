import React, { useMemo } from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { SceneData, SceneTiming, WordTiming } from "../types";
import { isWordHighlighted, rgba } from "../utils/color";

interface CaptionBarProps {
  scenes: SceneTiming[];
  sceneDefs: Map<string, SceneData>;
  accent: string;
}

interface CaptionChunk {
  id: string;
  sceneId: string;
  words: WordTiming[];
  startFrame: number;
  endFrame: number;
}

function buildCaptionChunks(scenes: SceneTiming[], maxWords = 8, maxChars = 48): CaptionChunk[] {
  const chunks: CaptionChunk[] = [];
  for (const scene of scenes) {
    let bucket: WordTiming[] = [];
    let charCount = 0;

    const flush = () => {
      if (bucket.length === 0) return;
      chunks.push({
        id: `${scene.id}_${chunks.length}`,
        sceneId: scene.id,
        words: bucket,
        startFrame: bucket[0].start_frame,
        endFrame: bucket[bucket.length - 1].end_frame,
      });
      bucket = [];
      charCount = 0;
    };

    for (const w of scene.words) {
      const nextLen = charCount + (bucket.length > 0 ? 1 : 0) + w.word.length;
      const endsSentence = /[.!?]$/.test(w.word);
      const softCharLimit = endsSentence ? maxChars + 14 : maxChars;
      if (bucket.length > 0 && (bucket.length >= maxWords + (endsSentence ? 1 : 0) || nextLen > softCharLimit)) {
        flush();
      }
      bucket.push(w);
      charCount += (bucket.length > 1 ? 1 : 0) + w.word.length;
      if (endsSentence && bucket.length >= 2) {
        flush();
      }
    }
    flush();
  }
  return chunks;
}

export const CaptionBar: React.FC<CaptionBarProps> = ({ scenes, sceneDefs, accent }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const chunks = useMemo(() => buildCaptionChunks(scenes), [scenes]);
  const holdTail = Math.round(fps * 0.28);
  const leadIn = Math.round(fps * 0.08);

  const activeChunk = useMemo(() => {
    for (let i = 0; i < chunks.length; i++) {
      const c = chunks[i];
      const nextStart = i + 1 < chunks.length ? chunks[i + 1].startFrame : Infinity;
      const visibleEnd = Math.min(c.endFrame + holdTail, nextStart - 1);
      if (frame >= c.startFrame - leadIn && frame <= visibleEnd) {
        return c;
      }
    }
    return null;
  }, [chunks, frame, holdTail, leadIn]);

  if (!activeChunk) {
    return null;
  }

  const sceneDef = sceneDefs.get(activeChunk.sceneId);
  const highlightTerms = sceneDef?.highlight_terms ?? [];

  const enter = spring({
    frame: Math.max(0, frame - (activeChunk.startFrame - leadIn)),
    fps,
    config: { damping: 22, stiffness: 260, mass: 0.7 },
  });
  const fadeOut = interpolate(
    frame,
    [activeChunk.endFrame + 2, activeChunk.endFrame + holdTail],
    [1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );

  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        bottom: 42,
        display: "flex",
        justifyContent: "center",
        padding: "0 96px",
        pointerEvents: "none",
        zIndex: 40,
      }}
    >
      <div
        style={{
          display: "inline-flex",
          flexWrap: "wrap",
          justifyContent: "center",
          alignItems: "center",
          rowGap: 6,
          columnGap: 7,
          maxWidth: 1320,
          padding: "14px 28px",
          borderRadius: 18,
          backgroundColor: "rgba(9, 13, 24, 0.86)",
          border: `1px solid rgba(255, 255, 255, 0.13)`,
          boxShadow: `0 18px 50px rgba(0, 0, 0, 0.58), 0 0 0 1px ${rgba(accent, 0.14)} inset`,
          backdropFilter: "blur(14px)",
          WebkitBackdropFilter: "blur(14px)",
          opacity: Math.min(enter, fadeOut),
          transform: `translateY(${(1 - enter) * 12}px)`,
        }}
      >
        {activeChunk.words.map((w, idx) => {
          const nextWordStart =
            idx + 1 < activeChunk.words.length
              ? activeChunk.words[idx + 1].start_frame
              : activeChunk.endFrame + 2;
          const isCurrent = frame >= w.start_frame && frame < Math.max(w.end_frame + 1, nextWordStart);
          const isSpoken = frame >= w.end_frame + 1 && !isCurrent;
          const isKeyword = isWordHighlighted(w.word, highlightTerms);

          return (
            <span
              key={`${activeChunk.id}_${idx}`}
              style={{
                fontSize: 31,
                lineHeight: 1.25,
                fontWeight: isCurrent ? 700 : isKeyword ? 600 : 500,
                letterSpacing: "-0.01em",
                padding: isCurrent ? "3px 10px" : "3px 4px",
                borderRadius: 9,
                color: isCurrent
                  ? "#FFFFFF"
                  : isKeyword
                    ? accent
                    : isSpoken
                      ? "#F1F5F9"
                      : "#8A99B3",
                backgroundColor: isCurrent
                  ? rgba(accent, isKeyword ? 0.34 : 0.24)
                  : "transparent",
                border: isCurrent
                  ? `1px solid ${rgba(accent, 0.65)}`
                  : "1px solid transparent",
                boxShadow: isCurrent ? `0 0 20px ${rgba(accent, 0.32)}` : "none",
                transform: isCurrent ? "translateY(-1.5px) scale(1.035)" : "translateY(0) scale(1)",
                display: "inline-block",
              }}
            >
              {w.word}
            </span>
          );
        })}
      </div>
    </div>
  );
};
