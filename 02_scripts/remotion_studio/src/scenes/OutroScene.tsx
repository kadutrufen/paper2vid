import React, { useMemo } from "react";
import { Audio, Sequence, staticFile, useCurrentFrame } from "remotion";
import { HighlightedText } from "../components/HighlightedText";
import { KickerBadge, SceneFrame } from "../components/SceneFrame";
import { SceneData, SceneStageProps, StoryboardData } from "../types";
import {
  easeOutCubic,
  easeOutExpo,
  findHeadlineHighlightDelay,
  getBulletText,
  resolveBulletBeats,
} from "../utils/beatSync";
import { rgba } from "../utils/color";

interface OutroSceneProps {
  scene: SceneData;
  storyboard: StoryboardData;
  stage: SceneStageProps;
  accent: string;
  secondary: string;
}

function resolveSfxUrl(src: string): string {
  return /^(https?:|data:)/i.test(src) ? src : staticFile(src);
}

export const OutroScene: React.FC<OutroSceneProps> = ({
  scene,
  storyboard,
  stage,
  accent,
  secondary,
}) => {
  const frame = useCurrentFrame();
  const contentDur = stage.contentDurationFrames;

  const titleMove = easeOutExpo(frame, 2, 13);
  const subMove = easeOutExpo(frame, 5, 12);
  const lineWidth = 320 * easeOutExpo(frame, 8, 20);
  const headlineHighlightDelay = useMemo(
    () => findHeadlineHighlightDelay(scene.headline, scene.highlight_terms, stage.sceneTiming, 12),
    [scene.headline, scene.highlight_terms, stage.sceneTiming]
  );

  const rows = useMemo(() => scene.bullets.slice(0, 3), [scene.bullets]);
  const rowBeats = useMemo(
    () => resolveBulletBeats(stage.sceneTiming, rows, "row", 12, 8),
    [stage.sceneTiming, rows]
  );
  const hasExplicit = rowBeats.some((b) => Boolean(b.triggerWord));
  const footerStart = hasExplicit && rowBeats.length > 0
    ? Math.min(Math.max(18, contentDur - 32), rowBeats[rowBeats.length - 1].startFrame + 14)
    : 26;
  const footerVisible = frame >= footerStart;
  const footerOp = easeOutCubic(frame, footerStart, 8);
  const footerMove = easeOutExpo(frame, footerStart, 13);

  let activeRowIdx = -1;
  for (let i = 0; i < rowBeats.length; i++) {
    if (frame >= rowBeats[i].startFrame) activeRowIdx = i;
  }

  const cardTickSrc = stage.sfx?.cardTick;

  return (
    <SceneFrame
      centered
      sceneIndex={stage.sceneIndex}
      contentDurationFrames={contentDur}
      isFirstScene={stage.isFirstScene}
      isLastScene={stage.isLastScene}
      incomingTransition={stage.incomingTransition}
      outgoingTransition={stage.outgoingTransition}
      cameraMotion={stage.cameraMotion}
    >
      {cardTickSrc
        ? rowBeats.map((beat, idx) => {
            if (beat.startFrame >= contentDur) return null;
            return (
              <Sequence
                key={`outro_tick_${idx}`}
                from={beat.startFrame}
                durationInFrames={Math.min(6, Math.max(1, contentDur - beat.startFrame))}
                name={`sfx_outro_tick_${idx + 1}`}
              >
                <Audio src={resolveSfxUrl(cardTickSrc)} volume={0.1} />
              </Sequence>
            );
          })
        : null}

      <div
        style={{
          maxWidth: 1320,
          width: "100%",
          textAlign: "center",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
        }}
      >
        <KickerBadge label={scene.kicker || "KEY TAKEAWAY"} accent={accent} centered />

        <h2
          style={{
            margin: 0,
            fontSize: 62,
            lineHeight: 1.09,
            fontWeight: 800,
            letterSpacing: "-0.03em",
            color: "#F8FAFC",
            opacity: titleMove,
            transform: `translateY(${((1 - titleMove) * 24).toFixed(2)}px)`,
          }}
        >
          <HighlightedText
            text={scene.headline}
            terms={scene.highlight_terms}
            accent={accent}
            delayFrames={headlineHighlightDelay}
          />
        </h2>

        {scene.subheadline && (
          <p
            style={{
              margin: "20px 0 0 0",
              maxWidth: 980,
              fontSize: 25,
              lineHeight: 1.44,
              color: "#CBD5E1",
              opacity: subMove,
              transform: `translateY(${((1 - subMove) * 14).toFixed(2)}px)`,
            }}
          >
            {scene.subheadline}
          </p>
        )}

        <div
          style={{
            width: lineWidth,
            height: 3,
            margin: "30px 0",
            borderRadius: 999,
            background: `linear-gradient(90deg, transparent, ${accent}, ${secondary}, transparent)`,
          }}
        />

        {rows.length > 0 && (
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              gap: 14,
              width: "100%",
              maxWidth: 960,
              marginBottom: 30,
            }}
          >
            {rows.map((entry, idx) => {
              const start = rowBeats[idx].startFrame;
              const visible = frame >= start;
              const op = easeOutCubic(frame, start, 7);
              const move = easeOutExpo(frame, start, 13);
              const isActive = idx === activeRowIdx;
              return (
                <div
                  key={idx}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 16,
                    textAlign: "left",
                    padding: "16px 24px",
                    borderRadius: 16,
                    backgroundColor: isActive ? "rgba(18, 29, 50, 0.9)" : "rgba(15, 23, 42, 0.72)",
                    border: `1px solid ${rgba(accent, isActive ? 0.56 : 0.24)}`,
                    boxShadow: isActive
                      ? `0 16px 36px rgba(0, 0, 0, 0.44), 0 0 24px ${rgba(accent, 0.14)}`
                      : "0 14px 32px rgba(0, 0, 0, 0.36)",
                    visibility: visible ? "visible" : "hidden",
                    opacity: op,
                    transform: `translateY(${((1 - move) * 18).toFixed(2)}px)`,
                  }}
                >
                  <span
                    className="font-mono"
                    style={{
                      fontSize: 13,
                      fontWeight: 700,
                      color: isActive ? "#0A0E17" : accent,
                      padding: "4px 9px",
                      borderRadius: 8,
                      backgroundColor: isActive ? accent : rgba(accent, 0.14),
                      border: `1px solid ${rgba(accent, 0.48)}`,
                      flexShrink: 0,
                    }}
                  >
                    0{idx + 1}
                  </span>
                  <span style={{ fontSize: 21, lineHeight: 1.38, color: "#F1F5F9" }}>
                    <HighlightedText
                      text={getBulletText(entry)}
                      terms={scene.highlight_terms}
                      accent={accent}
                      pill={false}
                    />
                  </span>
                </div>
              );
            })}
          </div>
        )}

        {/* Source citation plaque */}
        <div
          style={{
            padding: "16px 30px",
            borderRadius: 16,
            backgroundColor: "rgba(9, 13, 24, 0.78)",
            border: "1px solid rgba(255, 255, 255, 0.12)",
            visibility: footerVisible ? "visible" : "hidden",
            opacity: footerOp,
            transform: `translateY(${((1 - footerMove) * 14).toFixed(2)}px)`,
          }}
        >
          <div
            className="font-mono uppercase"
            style={{ fontSize: 11, letterSpacing: "0.2em", color: accent, marginBottom: 4 }}
          >
            SOURCE MANUSCRIPT
          </div>
          <div style={{ fontSize: 18, fontWeight: 600, color: "#E2E8F0" }}>
            {storyboard.authors_short} ({storyboard.year}) — {storyboard.title}
            {storyboard.venue ? ` · ${storyboard.venue}` : ""}
          </div>
        </div>
      </div>
    </SceneFrame>
  );
};
