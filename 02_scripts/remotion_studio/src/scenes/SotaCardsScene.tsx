import React, { useMemo } from "react";
import { Audio, Sequence, staticFile, useCurrentFrame } from "remotion";
import { HighlightedText } from "../components/HighlightedText";
import { KickerBadge, SceneFrame } from "../components/SceneFrame";
import { SceneData, SceneStageProps } from "../types";
import {
  clamp01,
  easeOutBack,
  easeOutCubic,
  easeOutExpo,
  findHeadlineHighlightDelay,
  getBulletText,
  resolveBulletBeats,
} from "../utils/beatSync";
import { rgba, splitLabelDetail } from "../utils/color";

interface SotaCardsSceneProps {
  scene: SceneData;
  stage: SceneStageProps;
  accent: string;
  secondary: string;
}

function resolveSfxUrl(src: string): string {
  return /^(https?:|data:)/i.test(src) ? src : staticFile(src);
}

export const SotaCardsScene: React.FC<SotaCardsSceneProps> = ({
  scene,
  stage,
  accent,
  secondary,
}) => {
  const frame = useCurrentFrame();
  const contentDur = stage.contentDurationFrames;

  // Stagger kicker (f=0), headline (f=2), subheadline (f=5)
  const headlineMove = easeOutExpo(frame, 2, 12);
  const subMove = easeOutExpo(frame, 5, 12);
  const headlineHighlightDelay = useMemo(
    () => findHeadlineHighlightDelay(scene.headline, scene.highlight_terms, stage.sceneTiming, 12),
    [scene.headline, scene.highlight_terms, stage.sceneTiming]
  );

  const cards = useMemo(
    () => (scene.bullets.length > 0 ? scene.bullets.slice(0, 4) : [scene.narration]),
    [scene.bullets, scene.narration]
  );
  const count = cards.length;
  const columns = count <= 3 ? count : 2;
  const beats = useMemo(
    () => resolveBulletBeats(stage.sceneTiming, cards, "card", 12, 8),
    [stage.sceneTiming, cards]
  );
  const hasExplicitTriggers = beats.some((b) => Boolean(b.triggerWord));

  // Focus whichever revealed card owns the active spoken window
  const activeIdx = useMemo(() => {
    if (hasExplicitTriggers) {
      let current = -1;
      for (let i = 0; i < beats.length; i++) {
        if (frame >= beats[i].startFrame) current = i;
      }
      return current;
    }
    const slotFrames = Math.max(24, Math.floor((contentDur - 18) / count));
    return frame >= beats[0].startFrame
      ? Math.min(count - 1, Math.floor((frame - beats[0].startFrame) / slotFrames))
      : -1;
  }, [hasExplicitTriggers, beats, frame, contentDur, count]);

  const cardTickSrc = stage.sfx?.cardTick;

  return (
    <SceneFrame
      sceneIndex={stage.sceneIndex}
      contentDurationFrames={contentDur}
      isFirstScene={stage.isFirstScene}
      isLastScene={stage.isLastScene}
      incomingTransition={stage.incomingTransition}
      outgoingTransition={stage.outgoingTransition}
      cameraMotion={stage.cameraMotion}
    >
      {cardTickSrc
        ? beats.map((beat, idx) => {
            if (beat.startFrame >= contentDur) return null;
            return (
              <Sequence
                key={`sota_tick_${idx}`}
                from={beat.startFrame}
                durationInFrames={Math.min(6, Math.max(1, contentDur - beat.startFrame))}
                name={`sfx_sota_tick_${idx + 1}`}
              >
                <Audio src={resolveSfxUrl(cardTickSrc)} volume={0.1} />
              </Sequence>
            );
          })
        : null}

      <div style={{ marginBottom: 38 }}>
        <KickerBadge label={scene.kicker || "STATE OF THE ART"} accent={accent} />
        <h2
          style={{
            margin: 0,
            fontSize: 52,
            lineHeight: 1.12,
            fontWeight: 800,
            letterSpacing: "-0.026em",
            color: "#F8FAFC",
            maxWidth: 1460,
            opacity: headlineMove,
            transform: `translateY(${((1 - headlineMove) * 18).toFixed(2)}px)`,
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
              margin: "12px 0 0 0",
              fontSize: 23,
              color: "#94A3B8",
              maxWidth: 1220,
              opacity: subMove,
              transform: `translateY(${((1 - subMove) * 12).toFixed(2)}px)`,
            }}
          >
            {scene.subheadline}
          </p>
        )}
      </div>

      <div
        style={{
          flex: 1,
          display: "grid",
          gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`,
          gap: 28,
          alignItems: "stretch",
          perspective: "1400px",
          maxHeight: count === 4 ? 540 : 490,
        }}
      >
        {cards.map((entry, idx) => {
          const start = beats[idx].startFrame;
          const visible = frame >= start;
          const op = easeOutCubic(frame, start, 7);
          const enter = easeOutBack(frame, start, 14, 0.72);
          const nextStart = hasExplicitTriggers
            ? idx + 1 < beats.length
              ? beats[idx + 1].startFrame
              : contentDur - 12
            : beats[0].startFrame + (idx + 1) * Math.max(24, Math.floor((contentDur - 18) / count));
          const spanStart = hasExplicitTriggers
            ? start
            : beats[0].startFrame + idx * Math.max(24, Math.floor((contentDur - 18) / count));
          const cardProgress = visible ? clamp01((frame - spanStart) / Math.max(12, nextStart - spanStart)) : 0;
          const isFocused = idx === activeIdx;
          const raw = getBulletText(entry);
          const { label, detail } = splitLabelDetail(raw, `Pillar 0${idx + 1}`);
          const tint = idx % 2 === 0 ? accent : secondary;
          const tiltY = (1 - easeOutExpo(frame, start, 14)) * 9;
          const rimGlow = isFocused ? 1 : 0.36;

          return (
            <div
              key={idx}
              style={{
                position: "relative",
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
                padding: count === 4 ? "30px 32px" : "38px 36px",
                borderRadius: 24,
                background: isFocused
                  ? "linear-gradient(155deg, rgba(20, 30, 52, 0.94) 0%, rgba(12, 18, 32, 0.9) 100%)"
                  : "rgba(15, 23, 42, 0.66)",
                border: `1px solid ${isFocused ? rgba(tint, 0.56) : "rgba(255, 255, 255, 0.10)"}`,
                boxShadow: isFocused
                  ? `0 28px 65px rgba(0, 0, 0, 0.55), 0 0 42px ${rgba(tint, 0.18)}`
                  : "0 18px 42px rgba(0, 0, 0, 0.36)",
                backdropFilter: "blur(16px)",
                overflow: "hidden",
                visibility: visible ? "visible" : "hidden",
                opacity: op,
                transform: `translateY(${((1 - enter) * 34).toFixed(2)}px) rotateY(${tiltY.toFixed(2)}deg)`,
              }}
            >
              {/* Luminous top rim */}
              <div
                style={{
                  position: "absolute",
                  top: 0,
                  left: 0,
                  right: 0,
                  height: 3,
                  background: `linear-gradient(90deg, ${tint}, transparent 85%)`,
                  opacity: rimGlow,
                }}
              />

              <div>
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    marginBottom: 22,
                  }}
                >
                  <div
                    className="font-mono"
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      width: 48,
                      height: 48,
                      borderRadius: 14,
                      fontSize: 18,
                      fontWeight: 700,
                      color: tint,
                      backgroundColor: rgba(tint, 0.14),
                      border: `1px solid ${rgba(tint, 0.42)}`,
                    }}
                  >
                    {String(idx + 1).padStart(2, "0")}
                  </div>
                  <div
                    className="font-mono uppercase"
                    style={{
                      fontSize: 11,
                      letterSpacing: "0.18em",
                      color: isFocused ? tint : "#64748B",
                    }}
                  >
                    {isFocused ? "ACTIVE NODE" : `BASELINE // 0${idx + 1}`}
                  </div>
                </div>

                <h3
                  style={{
                    margin: "0 0 14px 0",
                    fontSize: count === 4 ? 26 : 30,
                    lineHeight: 1.2,
                    fontWeight: 700,
                    letterSpacing: "-0.018em",
                    color: "#F8FAFC",
                  }}
                >
                  {label}
                </h3>

                <p
                  style={{
                    margin: 0,
                    fontSize: count === 4 ? 20 : 22,
                    lineHeight: 1.5,
                    color: "#CBD5E1",
                  }}
                >
                  <HighlightedText
                    text={detail}
                    terms={scene.highlight_terms}
                    accent={tint}
                    pill={false}
                  />
                </p>
              </div>

              {/* Scanning bottom progress track */}
              <div
                style={{
                  marginTop: 26,
                  height: 4,
                  borderRadius: 999,
                  backgroundColor: "rgba(255, 255, 255, 0.08)",
                  overflow: "hidden",
                }}
              >
                <div
                  style={{
                    width: `${(cardProgress * 100).toFixed(1)}%`,
                    height: "100%",
                    borderRadius: 999,
                    background: `linear-gradient(90deg, ${rgba(tint, 0.6)}, ${tint})`,
                    boxShadow: `0 0 12px ${rgba(tint, 0.8)}`,
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </SceneFrame>
  );
};
