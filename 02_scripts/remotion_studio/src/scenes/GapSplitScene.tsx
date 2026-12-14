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
  resolveTriggerFrame,
} from "../utils/beatSync";
import { rgba, splitLabelDetail } from "../utils/color";

interface GapSplitSceneProps {
  scene: SceneData;
  stage: SceneStageProps;
  accent: string;
}

const GAP_ROSE = "#FB7185";

function resolveSfxUrl(src: string): string {
  return /^(https?:|data:)/i.test(src) ? src : staticFile(src);
}

export const GapSplitScene: React.FC<GapSplitSceneProps> = ({ scene, stage, accent }) => {
  const frame = useCurrentFrame();
  const contentDur = stage.contentDurationFrames;

  const headlineMove = easeOutExpo(frame, 2, 12);
  const subMove = easeOutExpo(frame, 5, 12);
  const headlineHighlightDelay = useMemo(
    () => findHeadlineHighlightDelay(scene.headline, scene.highlight_terms, stage.sceneTiming, 12),
    [scene.headline, scene.highlight_terms, stage.sceneTiming]
  );

  const midpoint = Math.max(1, Math.ceil(scene.bullets.length / 2));
  const leftItems = useMemo(() => scene.bullets.slice(0, midpoint), [scene.bullets, midpoint]);
  const rightItems = useMemo(() => {
    const raw = scene.bullets.slice(midpoint);
    return raw.length > 0 ? raw : ["Closes this bottleneck directly with a unified local architecture."];
  }, [scene.bullets, midpoint]);

  const leftBeats = useMemo(
    () => resolveBulletBeats(stage.sceneTiming, leftItems, "gap_L", 16, 8),
    [stage.sceneTiming, leftItems]
  );
  const rightBaseFallback = leftBeats.length > 0 ? leftBeats[leftBeats.length - 1].startFrame + 12 : 24;
  const rightBeats = useMemo(
    () => resolveBulletBeats(stage.sceneTiming, rightItems, "shift_R", rightBaseFallback, 8),
    [stage.sceneTiming, rightItems, rightBaseFallback]
  );

  const hasLeftTrig = leftBeats.some((b) => Boolean(b.triggerWord));
  const hasRightTrig = rightBeats.some((b) => Boolean(b.triggerWord));

  const shiftBeat = useMemo(() => {
    const fb = hasRightTrig && rightBeats.length > 0 ? Math.max(10, rightBeats[0].startFrame - 6) : 22;
    return resolveTriggerFrame(
      stage.sceneTiming,
      "shift_arrow",
      scene.shift_trigger_word,
      scene.shift_trigger_occurrence,
      fb
    );
  }, [stage.sceneTiming, scene.shift_trigger_word, scene.shift_trigger_occurrence, hasRightTrig, rightBeats]);

  // Shell panels lead their first bullet by 4 frames (staggered so independent elements never start identically)
  const leftPanelFrame = hasLeftTrig && leftBeats.length > 0 ? Math.max(8, leftBeats[0].startFrame - 4) : 8;
  const rightPanelFrame =
    scene.shift_trigger_word || hasRightTrig
      ? Math.max(shiftBeat.startFrame + 3, rightBeats.length > 0 ? rightBeats[0].startFrame - 4 : shiftBeat.startFrame + 3)
      : 16;
  const shiftFrame = shiftBeat.startFrame;

  const leftVisible = frame >= leftPanelFrame;
  const leftOp = easeOutCubic(frame, leftPanelFrame, 8);
  const leftSlide = easeOutExpo(frame, leftPanelFrame, 14);

  const rightVisible = frame >= rightPanelFrame;
  const rightOp = easeOutCubic(frame, rightPanelFrame, 8);
  const rightSlide = easeOutExpo(frame, rightPanelFrame, 14);

  const badgeVisible = frame >= shiftFrame;
  const badgePop = easeOutBack(frame, shiftFrame, 14, 1.35);
  const badgeRing = badgeVisible ? clamp01((frame - shiftFrame) / 22) : 0;

  // Identify most recently activated bullet across left and right for subtle edge emphasis
  const allStarts = [...leftBeats.map((b) => b.startFrame), ...rightBeats.map((b) => b.startFrame)];
  let activeFlatIdx = -1;
  let latestStart = -1;
  allStarts.forEach((s, i) => {
    if (frame >= s && s >= latestStart) {
      latestStart = s;
      activeFlatIdx = i;
    }
  });

  const cardTickSrc = stage.sfx?.cardTick;
  const shiftSfxSrc = stage.sfx?.transition || stage.sfx?.calloutLock;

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
        ? [...leftBeats, ...rightBeats].map((beat, idx) => {
            if (beat.startFrame >= contentDur) return null;
            return (
              <Sequence
                key={`gap_tick_${idx}`}
                from={beat.startFrame}
                durationInFrames={Math.min(6, Math.max(1, contentDur - beat.startFrame))}
                name={`sfx_gap_tick_${idx + 1}`}
              >
                <Audio src={resolveSfxUrl(cardTickSrc)} volume={0.1} />
              </Sequence>
            );
          })
        : null}

      {shiftSfxSrc && shiftFrame < contentDur ? (
        <Sequence
          from={Math.max(0, shiftFrame - 1)}
          durationInFrames={Math.min(12, Math.max(1, contentDur - shiftFrame))}
          name="sfx_gap_shift"
        >
          <Audio src={resolveSfxUrl(shiftSfxSrc)} volume={0.09} />
        </Sequence>
      ) : null}

      <div style={{ marginBottom: 34 }}>
        <KickerBadge label={scene.kicker || "THE RESEARCH GAP"} accent={accent} />
        <h2
          style={{
            margin: 0,
            fontSize: 52,
            lineHeight: 1.12,
            fontWeight: 800,
            letterSpacing: "-0.026em",
            color: "#F8FAFC",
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
          position: "relative",
          flex: 1,
          display: "grid",
          gridTemplateColumns: "1fr 1fr",
          gap: 44,
          alignItems: "stretch",
          maxHeight: 530,
        }}
      >
        {/* Left pane: Current Bottlenecks */}
        <div
          style={{
            position: "relative",
            borderRadius: 26,
            padding: "36px 40px",
            background: "linear-gradient(155deg, rgba(38, 17, 29, 0.76) 0%, rgba(15, 19, 32, 0.86) 100%)",
            border: `1px solid ${rgba(GAP_ROSE, rightVisible ? 0.28 : 0.48)}`,
            boxShadow: rightVisible
              ? "0 20px 50px rgba(0, 0, 0, 0.42)"
              : `0 24px 60px rgba(0, 0, 0, 0.48), 0 0 38px ${rgba(GAP_ROSE, 0.14)}`,
            backdropFilter: "blur(14px)",
            display: "flex",
            flexDirection: "column",
            overflow: "hidden",
            visibility: leftVisible ? "visible" : "hidden",
            opacity: leftOp,
            transform: `translateX(${((1 - leftSlide) * -44).toFixed(2)}px)`,
          }}
        >
          <div
            style={{
              position: "absolute",
              top: 0,
              left: 0,
              right: 0,
              height: 4,
              background: `linear-gradient(90deg, ${GAP_ROSE}, transparent)`,
            }}
          />
          <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 28 }}>
            <div
              style={{
                width: 36,
                height: 36,
                borderRadius: 10,
                backgroundColor: rgba(GAP_ROSE, 0.16),
                border: `1px solid ${rgba(GAP_ROSE, 0.45)}`,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                color: GAP_ROSE,
                fontSize: 20,
                fontWeight: 700,
              }}
            >
              ×
            </div>
            <span
              className="font-mono uppercase"
              style={{
                fontSize: 15,
                fontWeight: 700,
                letterSpacing: "0.18em",
                color: GAP_ROSE,
              }}
            >
              LIMITATION / STATUS QUO
            </span>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 22, flex: 1, justifyContent: "center" }}>
            {leftItems.map((entry, idx) => {
              const start = leftBeats[idx].startFrame;
              const visible = frame >= start;
              const op = easeOutCubic(frame, start, 7);
              const move = easeOutExpo(frame, start, 13);
              const isActive = activeFlatIdx === idx;
              const { label, detail } = splitLabelDetail(getBulletText(entry), `Bottleneck 0${idx + 1}`);
              return (
                <div
                  key={idx}
                  style={{
                    padding: "20px 24px",
                    borderRadius: 16,
                    backgroundColor: isActive ? "rgba(18, 13, 26, 0.78)" : "rgba(9, 13, 24, 0.56)",
                    border: `1px solid ${rgba(GAP_ROSE, isActive ? 0.55 : 0.18)}`,
                    boxShadow: isActive ? `0 0 24px ${rgba(GAP_ROSE, 0.16)}` : "none",
                    visibility: visible ? "visible" : "hidden",
                    opacity: op,
                    transform: `translateY(${((1 - move) * 18).toFixed(2)}px)`,
                  }}
                >
                  <div style={{ fontSize: 21, fontWeight: 700, color: "#FFE4E6", marginBottom: 6 }}>
                    {label}
                  </div>
                  <div style={{ fontSize: 20, lineHeight: 1.45, color: "#CBD5E1" }}>
                    <HighlightedText text={detail} terms={scene.highlight_terms} accent={GAP_ROSE} pill={false} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Center directional divider arrow firing on shift cue */}
        <div
          style={{
            position: "absolute",
            left: "50%",
            top: "50%",
            transform: `translate(-50%, -50%) scale(${badgePop.toFixed(4)})`,
            zIndex: 10,
            width: 68,
            height: 68,
            borderRadius: "50%",
            backgroundColor: "#0A0E17",
            border: `2px solid ${rgba(accent, 0.78)}`,
            boxShadow: `0 0 36px ${rgba(accent, 0.52)}, 0 12px 30px rgba(0, 0, 0, 0.7)`,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            visibility: badgeVisible ? "visible" : "hidden",
          }}
        >
          {badgeVisible && badgeRing < 1 && (
            <div
              style={{
                position: "absolute",
                inset: -10,
                borderRadius: "50%",
                border: `2px solid ${accent}`,
                opacity: (1 - badgeRing) * 0.8,
                transform: `scale(${(0.85 + badgeRing * 0.95).toFixed(3)})`,
                pointerEvents: "none",
              }}
            />
          )}
          <svg width="28" height="28" viewBox="0 0 24 24" fill="none">
            <path
              d="M5 12H19M19 12L13 6M19 12L13 18"
              stroke={accent}
              strokeWidth="2.6"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </div>

        {/* Right pane: This Paper's Approach */}
        <div
          style={{
            position: "relative",
            borderRadius: 26,
            padding: "36px 40px",
            background: `linear-gradient(155deg, ${rgba(accent, 0.17)} 0%, rgba(12, 20, 36, 0.92) 100%)`,
            border: `1px solid ${rgba(accent, 0.54)}`,
            boxShadow: `0 28px 70px rgba(0, 0, 0, 0.52), 0 0 48px ${rgba(accent, 0.16)}`,
            backdropFilter: "blur(14px)",
            display: "flex",
            flexDirection: "column",
            overflow: "hidden",
            visibility: rightVisible ? "visible" : "hidden",
            opacity: rightOp,
            transform: `translateX(${((1 - rightSlide) * 44).toFixed(2)}px)`,
          }}
        >
          <div
            style={{
              position: "absolute",
              top: 0,
              left: 0,
              right: 0,
              height: 4,
              background: `linear-gradient(90deg, ${accent}, transparent)`,
            }}
          />
          <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 28 }}>
            <div
              style={{
                width: 36,
                height: 36,
                borderRadius: 10,
                backgroundColor: rgba(accent, 0.18),
                border: `1px solid ${rgba(accent, 0.52)}`,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                color: accent,
                fontSize: 18,
                fontWeight: 800,
              }}
            >
              ✓
            </div>
            <span
              className="font-mono uppercase"
              style={{
                fontSize: 15,
                fontWeight: 700,
                letterSpacing: "0.18em",
                color: accent,
              }}
            >
              THIS PAPER&apos;S SHIFT
            </span>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 22, flex: 1, justifyContent: "center" }}>
            {rightItems.map((entry, idx) => {
              const start = rightBeats[idx].startFrame;
              const visible = frame >= start;
              const op = easeOutCubic(frame, start, 7);
              const move = easeOutExpo(frame, start, 13);
              const isActive = activeFlatIdx === leftItems.length + idx;
              const { label, detail } = splitLabelDetail(getBulletText(entry), `Breakthrough 0${idx + 1}`);
              return (
                <div
                  key={idx}
                  style={{
                    padding: "20px 24px",
                    borderRadius: 16,
                    backgroundColor: isActive ? "rgba(10, 22, 34, 0.82)" : "rgba(9, 13, 24, 0.62)",
                    border: `1px solid ${rgba(accent, isActive ? 0.62 : 0.28)}`,
                    boxShadow: isActive ? `0 0 26px ${rgba(accent, 0.18)}` : "none",
                    visibility: visible ? "visible" : "hidden",
                    opacity: op,
                    transform: `translateY(${((1 - move) * 18).toFixed(2)}px)`,
                  }}
                >
                  <div style={{ fontSize: 21, fontWeight: 700, color: "#FFFFFF", marginBottom: 6 }}>
                    {label}
                  </div>
                  <div style={{ fontSize: 20, lineHeight: 1.45, color: "#E2E8F0" }}>
                    <HighlightedText text={detail} terms={scene.highlight_terms} accent={accent} pill={false} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </SceneFrame>
  );
};
