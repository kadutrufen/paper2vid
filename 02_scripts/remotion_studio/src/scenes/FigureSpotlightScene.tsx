import React from "react";
import { Easing, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { HighlightedText } from "../components/HighlightedText";
import { KickerBadge, SceneFrame } from "../components/SceneFrame";
import { SceneData } from "../types";
import { rgba, splitLabelDetail } from "../utils/color";

interface FigureSpotlightSceneProps {
  scene: SceneData;
  accent: string;
}

function resolveImageUrl(path: string): string {
  if (/^(https?:|data:)/i.test(path)) {
    return path;
  }
  return staticFile(path);
}

export const FigureSpotlightScene: React.FC<FigureSpotlightSceneProps> = ({ scene, accent }) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const headerSpring = spring({
    frame,
    fps,
    config: { damping: 20, stiffness: 160, mass: 0.8 },
  });
  const plateSpring = spring({
    frame: Math.max(0, frame - 6),
    fps,
    config: { damping: 18, stiffness: 120, mass: 0.9 },
  });
  const calloutSpring = spring({
    frame: Math.max(0, frame - 24),
    fps,
    config: { damping: 16, stiffness: 170, mass: 0.75 },
  });

  const hasSidebar = scene.bullets.length > 0;
  const anchorX = scene.callout_point ? scene.callout_point[0] : 0.62;
  const anchorY = scene.callout_point ? scene.callout_point[1] : 0.42;
  const originX = Math.min(0.76, Math.max(0.24, anchorX));
  const originY = Math.min(0.76, Math.max(0.24, anchorY));

  // Gentle Ken Burns slow zoom centered near the annotated region
  const zoom = interpolate(frame, [0, durationInFrames], [1.0, 1.095], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.inOut(Easing.sin),
  });
  const mappedX = (originX + (anchorX - originX) * zoom) * 100;
  const mappedY = (originY + (anchorY - originY) * zoom) * 100;
  const pingPhase = (frame % 48) / 48;
  const placePillLeft = anchorX > 0.56;
  const placePillTop = anchorY > 0.62;

  return (
    <SceneFrame>
      <div
        style={{
          marginBottom: 24,
          opacity: headerSpring,
          transform: `translateY(${(1 - headerSpring) * 16}px)`,
        }}
      >
        <KickerBadge label={scene.kicker || "METHOD & HERO FIGURE"} accent={accent} />
        <h2
          style={{
            margin: 0,
            fontSize: 48,
            lineHeight: 1.12,
            fontWeight: 800,
            letterSpacing: "-0.024em",
            color: "#F8FAFC",
          }}
        >
          <HighlightedText text={scene.headline} terms={scene.highlight_terms} accent={accent} />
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
            border: `1px solid ${rgba(accent, 0.34)}`,
            boxShadow: `0 28px 80px rgba(0, 0, 0, 0.62), 0 0 42px ${rgba(accent, 0.12)}`,
            overflow: "hidden",
            opacity: plateSpring,
            transform: `translateY(${(1 - plateSpring) * 28}px) scale(${0.97 + plateSpring * 0.03})`,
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
                MANUSCRIPT FIGURE // SPOTLIGHT
              </span>
            </div>
            <span className="font-mono" style={{ fontSize: 11, color: accent, letterSpacing: "0.1em" }}>
              ZOOM {zoom.toFixed(2)}×
            </span>
          </div>

          {/* Inner matte + Ken Burns layer */}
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
                transform: `scale(${zoom})`,
                transformOrigin: `${originX * 100}% ${originY * 100}%`,
              }}
            >
              {scene.figure_path ? (
                <Img
                  src={resolveImageUrl(scene.figure_path)}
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

            {/* Animated callout reticle & floating glass annotation */}
            {scene.callout && (
              <>
                <svg
                  width="100%"
                  height="100%"
                  viewBox="0 0 100 100"
                  preserveAspectRatio="none"
                  style={{ position: "absolute", inset: 0, pointerEvents: "none", opacity: calloutSpring }}
                >
                  <line
                    x1={mappedX}
                    y1={mappedY}
                    x2={placePillLeft ? 20 : 80}
                    y2={placePillTop ? 12 : 89}
                    stroke={accent}
                    strokeWidth="0.32"
                    strokeDasharray="1.1 0.8"
                  />
                </svg>

                <div
                  style={{
                    position: "absolute",
                    left: `${mappedX}%`,
                    top: `${mappedY}%`,
                    transform: `translate(-50%, -50%) scale(${calloutSpring})`,
                    pointerEvents: "none",
                  }}
                >
                  <div
                    style={{
                      position: "absolute",
                      inset: -14,
                      borderRadius: "50%",
                      border: `2px solid ${accent}`,
                      opacity: (1 - pingPhase) * 0.85,
                      transform: `scale(${0.6 + pingPhase * 1.45})`,
                    }}
                  />
                  <div
                    style={{
                      width: 18,
                      height: 18,
                      borderRadius: "50%",
                      backgroundColor: accent,
                      border: "3px solid #0A0E17",
                      boxShadow: `0 0 22px ${accent}`,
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
                    backgroundColor: "rgba(9, 13, 24, 0.92)",
                    border: `1px solid ${rgba(accent, 0.62)}`,
                    boxShadow: `0 12px 30px rgba(0, 0, 0, 0.55), 0 0 20px ${rgba(accent, 0.2)}`,
                    opacity: calloutSpring,
                    transform: `translateY(${(1 - calloutSpring) * 10}px)`,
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

        {/* Optional right annotation rail */}
        {hasSidebar && (
          <div style={{ display: "flex", flexDirection: "column", gap: 18, justifyContent: "center" }}>
            {scene.subheadline && (
              <p style={{ margin: "0 0 6px 0", fontSize: 21, lineHeight: 1.45, color: "#CBD5E1" }}>
                {scene.subheadline}
              </p>
            )}
            {scene.bullets.slice(0, 4).map((raw, idx) => {
              const stepSpring = spring({
                frame: Math.max(0, frame - (16 + idx * 9)),
                fps,
                config: { damping: 18, stiffness: 150 },
              });
              const { label, detail } = splitLabelDetail(raw, `Step 0${idx + 1}`);
              return (
                <div
                  key={idx}
                  style={{
                    padding: "20px 22px",
                    borderRadius: 18,
                    backgroundColor: "rgba(15, 23, 42, 0.76)",
                    border: "1px solid rgba(255, 255, 255, 0.11)",
                    borderLeft: `3px solid ${accent}`,
                    boxShadow: "0 16px 36px rgba(0, 0, 0, 0.35)",
                    opacity: stepSpring,
                    transform: `translateX(${(1 - stepSpring) * 32}px)`,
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
