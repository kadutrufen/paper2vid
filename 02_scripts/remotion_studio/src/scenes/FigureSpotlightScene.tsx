import React, { useMemo } from "react";
import { Audio, Img, Sequence, staticFile, useCurrentFrame } from "remotion";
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

interface FigureSpotlightSceneProps {
  scene: SceneData;
  stage: SceneStageProps;
  accent: string;
}

function resolveAssetUrl(path: string): string {
  if (/^(https?:|data:)/i.test(path)) {
    return path;
  }
  return staticFile(path);
}

export const FigureSpotlightScene: React.FC<FigureSpotlightSceneProps> = ({
  scene,
  stage,
  accent,
}) => {
  const frame = useCurrentFrame();
  const contentDur = stage.contentDurationFrames;

  // Staggered chrome entrance: kicker f=0, headline f=2, figure plate f=4, subheadline f=7
  const headlineMove = easeOutExpo(frame, 2, 12);
  const plateMove = easeOutExpo(frame, 4, 14);
  const plateOp = easeOutCubic(frame, 4, 7);
  const subMove = easeOutExpo(frame, 7, 12);
  const headlineHighlightDelay = useMemo(
    () => findHeadlineHighlightDelay(scene.headline, scene.highlight_terms, stage.sceneTiming, 12),
    [scene.headline, scene.highlight_terms, stage.sceneTiming]
  );

  const sidebarItems = useMemo(() => scene.bullets.slice(0, 4), [scene.bullets]);
  const hasSidebar = sidebarItems.length > 0;
  const railBeats = useMemo(
    () => resolveBulletBeats(stage.sceneTiming, sidebarItems, "rail", 16, 9),
    [stage.sceneTiming, sidebarItems]
  );

  const calloutBeat = useMemo(
    () =>
      resolveTriggerFrame(
        stage.sceneTiming,
        "callout_lock",
        scene.callout_trigger_word,
        scene.callout_trigger_occurrence,
        24
      ),
    [stage.sceneTiming, scene.callout_trigger_word, scene.callout_trigger_occurrence]
  );
  const calloutFrame = calloutBeat.startFrame;
  const calloutActive = Boolean(scene.callout) && frame >= calloutFrame;

  const anchorX = scene.callout_point ? scene.callout_point[0] : 0.62;
  const anchorY = scene.callout_point ? scene.callout_point[1] : 0.42;
  // Balanced vertical clamp prevents high anchors from pushing bottom figure rows past the matte edge.
  const originX = Math.min(0.76, Math.max(0.24, anchorX));
  const originY = Math.min(0.66, Math.max(0.42, anchorY));

  let zoom = 1.0;
  if (stage.cameraMotion !== "none") {
    if (scene.callout && scene.callout_trigger_word) {
      const preDrift = 0.018 * clamp01(frame / Math.max(1, calloutFrame));
      const lockZoom = 0.052 * easeOutExpo(frame, calloutFrame, 28);
      zoom = 1.0 + preDrift + lockZoom;
    } else {
      zoom = 1.0 + 0.072 * clamp01(frame / Math.max(1, contentDur));
    }
  }

  const mappedX = (originX + (anchorX - originX) * zoom) * 100;
  const mappedY = (originY + (anchorY - originY) * zoom) * 100;
  const placePillLeft = anchorX > 0.56;
  const placePillTop = anchorY > 0.62;
  const pillTargetX = placePillLeft ? 20 : 80;
  const pillTargetY = placePillTop ? 12 : 89;

  // Stagger reticle (+0f), dashed leader draw-on (+2f), and KEY INSIGHT pill (+4f)
  const reticleScale = easeOutBack(frame, calloutFrame, 12, 1.32);
  const lineDraw = easeOutExpo(frame, calloutFrame + 2, 12);
  const pillOp = easeOutCubic(frame, calloutFrame + 4, 7);
  const pillSlide = easeOutExpo(frame, calloutFrame + 4, 12);
  const pingPhase = calloutActive ? ((frame - calloutFrame) % 48) / 48 : 0;

  const lineEndX = mappedX + (pillTargetX - mappedX) * lineDraw;
  const lineEndY = mappedY + (pillTargetY - mappedY) * lineDraw;

  let activeRailIdx = -1;
  for (let i = 0; i < railBeats.length; i++) {
    if (frame >= railBeats[i].startFrame) activeRailIdx = i;
  }

  const cardTickSrc = stage.sfx?.cardTick;
  const calloutLockSrc = stage.sfx?.calloutLock;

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
        ? railBeats.map((beat, idx) => {
            if (beat.startFrame >= contentDur) return null;
            return (
              <Sequence
                key={`rail_tick_${idx}`}
                from={beat.startFrame}
                durationInFrames={Math.min(6, Math.max(1, contentDur - beat.startFrame))}
                name={`sfx_rail_tick_${idx + 1}`}
              >
                <Audio src={resolveAssetUrl(cardTickSrc)} volume={0.1} />
              </Sequence>
            );
          })
        : null}

      {calloutLockSrc && scene.callout && calloutFrame < contentDur ? (
        <Sequence
          from={calloutFrame}
          durationInFrames={Math.min(10, Math.max(1, contentDur - calloutFrame))}
          name="sfx_callout_lock"
        >
          <Audio src={resolveAssetUrl(calloutLockSrc)} volume={0.12} />
        </Sequence>
      ) : null}

      <div style={{ marginBottom: 24 }}>
        <KickerBadge label={scene.kicker || "METHOD & HERO FIGURE"} accent={accent} />
        <h2
          style={{
            margin: 0,
            fontSize: 48,
            lineHeight: 1.12,
            fontWeight: 800,
            letterSpacing: "-0.024em",
            color: "#F8FAFC",
            opacity: headlineMove,
            transform: `translateY(${((1 - headlineMove) * 16).toFixed(2)}px)`,
          }}
        >
          <HighlightedText
            text={scene.headline}
            terms={scene.highlight_terms}
            accent={accent}
            delayFrames={headlineHighlightDelay}
          />
        </h2>
      </div>

      <div
        style={{
          flex: 1,
          display: "grid",
          gridTemplateColumns: hasSidebar ? "1.85fr 1fr" : "1fr",
          gap: 32,
          minHeight: 0,
          alignItems: "stretch",
        }}
      >
        {/* Framed figure viewport */}
        <div
          style={{
            display: "flex",
            flexDirection: "column",
            borderRadius: 22,
            backgroundColor: "rgba(13, 19, 34, 0.9)",
            border: `1px solid ${rgba(accent, calloutActive ? 0.56 : 0.3)}`,
            boxShadow: calloutActive
              ? `0 28px 80px rgba(0, 0, 0, 0.62), 0 0 48px ${rgba(accent, 0.2)}`
              : `0 28px 80px rgba(0, 0, 0, 0.62), 0 0 32px ${rgba(accent, 0.1)}`,
            overflow: "hidden",
            opacity: plateOp,
            transform: `translateY(${((1 - plateMove) * 24).toFixed(2)}px) scale(${(0.975 + plateMove * 0.025).toFixed(4)})`,
            maxWidth: hasSidebar ? "100%" : 1460,
            width: "100%",
            margin: hasSidebar ? 0 : "0 auto",
          }}
        >
          {/* Studio window bar */}
          <div
            style={{
              height: 40,
              padding: "0 18px",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              borderBottom: "1px solid rgba(255, 255, 255, 0.08)",
              backgroundColor: "rgba(9, 13, 24, 0.85)",
              flexShrink: 0,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span style={{ width: 9, height: 9, borderRadius: "50%", backgroundColor: "rgba(255,255,255,0.22)" }} />
              <span style={{ width: 9, height: 9, borderRadius: "50%", backgroundColor: "rgba(255,255,255,0.22)" }} />
              <span style={{ width: 9, height: 9, borderRadius: "50%", backgroundColor: accent }} />
              <span
                className="font-mono uppercase"
                style={{ fontSize: 11, letterSpacing: "0.18em", color: "#94A3B8", marginLeft: 8 }}
              >
                MANUSCRIPT FIGURE // {calloutActive ? "TARGET LOCK" : "SPOTLIGHT"}
              </span>
            </div>
            <span className="font-mono" style={{ fontSize: 11, color: accent, letterSpacing: "0.1em" }}>
              ZOOM {zoom.toFixed(2)}×
            </span>
          </div>

          {/* Inner matte + targeted focus-zoom layer */}
          <div
            style={{
              position: "relative",
              flex: 1,
              margin: 14,
              borderRadius: 14,
              overflow: "hidden",
              backgroundColor: "#0F172A",
              border: "1px solid rgba(255,255,255,0.08)",
            }}
          >
            <div
              style={{
                position: "absolute",
                inset: 0,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                transform: `scale(${zoom.toFixed(4)})`,
                transformOrigin: `${(originX * 100).toFixed(2)}% ${(originY * 100).toFixed(2)}%`,
              }}
            >
              {scene.figure_path ? (
                <Img
                  src={resolveAssetUrl(scene.figure_path)}
                  style={{
                    width: "100%",
                    height: "100%",
                    objectFit: "contain",
                  }}
                />
              ) : (
                <div
                  className="font-mono"
                  style={{
                    color: "#94A3B8",
                    fontSize: 18,
                    padding: 36,
                    border: "1px dashed rgba(148, 163, 184, 0.35)",
                    borderRadius: 16,
                  }}
                >
                  Set figure_path in storyboard.json to spotlight an extracted manuscript figure
                </div>
              )}
            </div>

            {/* Hidden until callout_trigger_word fires, then reticle -> draw-on leader -> KEY INSIGHT pill */}
            {calloutActive && (
              <>
                <svg
                  width="100%"
                  height="100%"
                  viewBox="0 0 100 100"
                  preserveAspectRatio="none"
                  style={{
                    position: "absolute",
                    inset: 0,
                    pointerEvents: "none",
                    opacity: lineDraw > 0 ? 1 : 0,
                  }}
                >
                  <line
                    x1={mappedX}
                    y1={mappedY}
                    x2={lineEndX}
                    y2={lineEndY}
                    stroke={accent}
                    strokeWidth="0.34"
                    strokeDasharray="1.1 0.75"
                  />
                </svg>

                <div
                  style={{
                    position: "absolute",
                    left: `${mappedX}%`,
                    top: `${mappedY}%`,
                    transform: `translate(-50%, -50%) scale(${reticleScale.toFixed(4)})`,
                    pointerEvents: "none",
                  }}
                >
                  <div
                    style={{
                      position: "absolute",
                      inset: -16,
                      borderRadius: "50%",
                      border: `2px solid ${accent}`,
                      opacity: (1 - pingPhase) * 0.88,
                      transform: `scale(${(0.55 + pingPhase * 1.5).toFixed(3)})`,
                    }}
                  />
                  <div
                    style={{
                      width: 18,
                      height: 18,
                      borderRadius: "50%",
                      backgroundColor: accent,
                      border: "3px solid #0A0E17",
                      boxShadow: `0 0 24px ${accent}`,
                    }}
                  />
                </div>

                <div
                  style={{
                    position: "absolute",
                    left: placePillLeft ? 16 : undefined,
                    right: placePillLeft ? undefined : 16,
                    top: placePillTop ? 14 : undefined,
                    bottom: placePillTop ? undefined : 14,
                    maxWidth: "39%",
                    padding: "10px 15px",
                    borderRadius: 12,
                    backgroundColor: "rgba(9, 13, 24, 0.93)",
                    border: `1px solid ${rgba(accent, 0.68)}`,
                    boxShadow: `0 12px 30px rgba(0, 0, 0, 0.55), 0 0 22px ${rgba(accent, 0.24)}`,
                    visibility: frame >= calloutFrame + 4 ? "visible" : "hidden",
                    opacity: pillOp,
                    transform: `translateY(${((1 - pillSlide) * 12).toFixed(2)}px)`,
                  }}
                >
                  <div
                    className="font-mono uppercase"
                    style={{ fontSize: 10, letterSpacing: "0.18em", color: accent, marginBottom: 3, fontWeight: 700 }}
                  >
                    KEY INSIGHT
                  </div>
                  <div style={{ fontSize: 15, lineHeight: 1.32, fontWeight: 600, color: "#F8FAFC" }}>
                    {scene.callout}
                  </div>
                </div>
              </>
            )}
          </div>

          {scene.figure_caption && (
            <div
              className="font-mono"
              style={{
                padding: "0 20px 14px 20px",
                fontSize: 12.5,
                color: "#94A3B8",
                letterSpacing: "0.02em",
                flexShrink: 0,
              }}
            >
              {scene.figure_caption}
            </div>
          )}
        </div>

        {/* Right annotation rail — each card stays hidden in its slot until its trigger word */}
        {hasSidebar && (
          <div style={{ display: "flex", flexDirection: "column", gap: 18, justifyContent: "center" }}>
            {scene.subheadline && (
              <p
                style={{
                  margin: "0 0 6px 0",
                  fontSize: 21,
                  lineHeight: 1.45,
                  color: "#CBD5E1",
                  opacity: subMove,
                  transform: `translateY(${((1 - subMove) * 10).toFixed(2)}px)`,
                }}
              >
                {scene.subheadline}
              </p>
            )}
            {sidebarItems.map((entry, idx) => {
              const start = railBeats[idx].startFrame;
              const visible = frame >= start;
              const op = easeOutCubic(frame, start, 7);
              const slide = easeOutExpo(frame, start, 13);
              const isActive =
                idx === activeRailIdx && (!calloutActive || start > calloutFrame);
              const { label, detail } = splitLabelDetail(getBulletText(entry), `Step 0${idx + 1}`);
              return (
                <div
                  key={idx}
                  style={{
                    padding: "20px 22px",
                    borderRadius: 18,
                    backgroundColor: isActive ? "rgba(18, 29, 50, 0.9)" : "rgba(15, 23, 42, 0.74)",
                    border: `1px solid ${isActive ? rgba(accent, 0.48) : "rgba(255, 255, 255, 0.11)"}`,
                    borderLeft: `3px solid ${accent}`,
                    boxShadow: isActive
                      ? `0 18px 40px rgba(0, 0, 0, 0.42), 0 0 24px ${rgba(accent, 0.14)}`
                      : "0 16px 36px rgba(0, 0, 0, 0.35)",
                    visibility: visible ? "visible" : "hidden",
                    opacity: op,
                    transform: `translateX(${((1 - slide) * 30).toFixed(2)}px)`,
                  }}
                >
                  <div
                    className="font-mono uppercase"
                    style={{ fontSize: 12, fontWeight: 700, letterSpacing: "0.14em", color: accent, marginBottom: 6 }}
                  >
                    0{idx + 1} · {label}
                  </div>
                  <div style={{ fontSize: 19, lineHeight: 1.42, color: "#E2E8F0" }}>
                    <HighlightedText text={detail} terms={scene.highlight_terms} accent={accent} pill={false} />
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </SceneFrame>
  );
};
