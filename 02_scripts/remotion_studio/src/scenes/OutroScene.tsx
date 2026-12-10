import React from "react";
import { Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { HighlightedText } from "../components/HighlightedText";
import { KickerBadge, SceneFrame } from "../components/SceneFrame";
import { SceneData, StoryboardData } from "../types";
import { rgba } from "../utils/color";

interface OutroSceneProps {
  scene: SceneData;
  storyboard: StoryboardData;
  accent: string;
  secondary: string;
}

export const OutroScene: React.FC<OutroSceneProps> = ({
  scene,
  storyboard,
  accent,
  secondary,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const titleSpring = spring({
    frame: Math.max(0, frame - 3),
    fps,
    config: { damping: 18, stiffness: 140, mass: 0.85 },
  });
  const footerSpring = spring({
    frame: Math.max(0, frame - 26),
    fps,
    config: { damping: 20, stiffness: 150 },
  });
  const lineWidth = interpolate(frame, [10, 34], [0, 320], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });

  return (
    <SceneFrame centered>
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
            opacity: titleSpring,
            transform: `translateY(${(1 - titleSpring) * 28}px)`,
          }}
        >
          <HighlightedText text={scene.headline} terms={scene.highlight_terms} accent={accent} />
        </h2>

        {scene.subheadline && (
          <p
            style={{
              margin: "20px 0 0 0",
              maxWidth: 980,
              fontSize: 25,
              lineHeight: 1.44,
              color: "#CBD5E1",
              opacity: titleSpring,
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

        {scene.bullets.length > 0 && (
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
            {scene.bullets.slice(0, 3).map((item, idx) => {
              const s = spring({
                frame: Math.max(0, frame - (12 + idx * 8)),
                fps,
                config: { damping: 18, stiffness: 155 },
              });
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
                    backgroundColor: "rgba(15, 23, 42, 0.74)",
                    border: `1px solid ${rgba(accent, 0.26)}`,
                    boxShadow: "0 14px 32px rgba(0, 0, 0, 0.36)",
                    opacity: s,
                    transform: `translateY(${(1 - s) * 18}px)`,
                  }}
                >
                  <span
                    className="font-mono"
                    style={{
                      fontSize: 13,
                      fontWeight: 700,
                      color: accent,
                      padding: "4px 9px",
                      borderRadius: 8,
                      backgroundColor: rgba(accent, 0.14),
                      border: `1px solid ${rgba(accent, 0.35)}`,
                      flexShrink: 0,
                    }}
                  >
                    0{idx + 1}
                  </span>
                  <span style={{ fontSize: 21, lineHeight: 1.38, color: "#F1F5F9" }}>
                    <HighlightedText text={item} terms={scene.highlight_terms} accent={accent} pill={false} />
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
            opacity: footerSpring,
            transform: `translateY(${(1 - footerSpring) * 14}px)`,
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
