import React from "react";
import { spring, useCurrentFrame, useVideoConfig } from "remotion";
import { HighlightedText } from "../components/HighlightedText";
import { KickerBadge, SceneFrame } from "../components/SceneFrame";
import { SceneData } from "../types";
import { rgba, splitLabelDetail } from "../utils/color";

interface GapSplitSceneProps {
  scene: SceneData;
  accent: string;
}

const GAP_ROSE = "#FB7185";

export const GapSplitScene: React.FC<GapSplitSceneProps> = ({ scene, accent }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const headerSpring = spring({
    frame,
    fps,
    config: { damping: 20, stiffness: 160, mass: 0.8 },
  });
  const leftSpring = spring({
    frame: Math.max(0, frame - 8),
    fps,
    config: { damping: 18, stiffness: 135, mass: 0.85 },
  });
  const rightSpring = spring({
    frame: Math.max(0, frame - 16),
    fps,
    config: { damping: 18, stiffness: 135, mass: 0.85 },
  });
  const badgeSpring = spring({
    frame: Math.max(0, frame - 22),
    fps,
    config: { damping: 14, stiffness: 200, mass: 0.7 },
  });

  const midpoint = Math.max(1, Math.ceil(scene.bullets.length / 2));
  const leftItems = scene.bullets.slice(0, midpoint);
  const rightItems = scene.bullets.slice(midpoint);

  return (
    <SceneFrame>
      <div
        style={{
          marginBottom: 34,
          opacity: headerSpring,
          transform: `translateY(${(1 - headerSpring) * 18}px)`,
        }}
      >
        <KickerBadge label={scene.kicker || "THE RESEARCH GAP"} accent={accent} />
        <h2
          style={{
            margin: 0,
            fontSize: 52,
            lineHeight: 1.12,
            fontWeight: 800,
            letterSpacing: "-0.026em",
            color: "#F8FAFC",
          }}
        >
          <HighlightedText text={scene.headline} terms={scene.highlight_terms} accent={accent} />
        </h2>
        {scene.subheadline && (
          <p style={{ margin: "12px 0 0 0", fontSize: 23, color: "#94A3B8" }}>{scene.subheadline}</p>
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
            background: "linear-gradient(155deg, rgba(38, 17, 29, 0.72) 0%, rgba(15, 19, 32, 0.84) 100%)",
            border: `1px solid ${rgba(GAP_ROSE, 0.34)}`,
            boxShadow: `0 24px 60px rgba(0, 0, 0, 0.45)`,
            backdropFilter: "blur(14px)",
            display: "flex",
            flexDirection: "column",
            overflow: "hidden",
            opacity: leftSpring,
            transform: `translateX(${(1 - leftSpring) * -52}px)`,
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
            {leftItems.map((raw, idx) => {
              const itemSpring = spring({
                frame: Math.max(0, frame - (16 + idx * 8)),
                fps,
                config: { damping: 18, stiffness: 160 },
              });
              const { label, detail } = splitLabelDetail(raw, `Bottleneck 0${idx + 1}`);
              return (
                <div
                  key={idx}
                  style={{
                    padding: "20px 24px",
                    borderRadius: 16,
                    backgroundColor: "rgba(9, 13, 24, 0.56)",
                    border: "1px solid rgba(251, 113, 133, 0.18)",
                    opacity: itemSpring,
                    transform: `translateY(${(1 - itemSpring) * 16}px)`,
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

        {/* Center directional divider */}
        <div
          style={{
            position: "absolute",
            left: "50%",
            top: "50%",
            transform: `translate(-50%, -50%) scale(${badgeSpring})`,
            zIndex: 10,
            width: 68,
            height: 68,
            borderRadius: "50%",
            backgroundColor: "#0A0E17",
            border: `2px solid ${rgba(accent, 0.72)}`,
            boxShadow: `0 0 36px ${rgba(accent, 0.45)}, 0 12px 30px rgba(0, 0, 0, 0.7)`,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
          }}
        >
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
            background: `linear-gradient(155deg, ${rgba(accent, 0.16)} 0%, rgba(12, 20, 36, 0.9) 100%)`,
            border: `1px solid ${rgba(accent, 0.5)}`,
            boxShadow: `0 28px 70px rgba(0, 0, 0, 0.52), 0 0 48px ${rgba(accent, 0.14)}`,
            backdropFilter: "blur(14px)",
            display: "flex",
            flexDirection: "column",
            overflow: "hidden",
            opacity: rightSpring,
            transform: `translateX(${(1 - rightSpring) * 52}px)`,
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
            {(rightItems.length > 0 ? rightItems : ["Closes this bottleneck directly with a unified local architecture."]).map(
              (raw, idx) => {
                const itemSpring = spring({
                  frame: Math.max(0, frame - (24 + idx * 8)),
                  fps,
                  config: { damping: 18, stiffness: 160 },
                });
                const { label, detail } = splitLabelDetail(raw, `Breakthrough 0${idx + 1}`);
                return (
                  <div
                    key={idx}
                    style={{
                      padding: "20px 24px",
                      borderRadius: 16,
                      backgroundColor: "rgba(9, 13, 24, 0.62)",
                      border: `1px solid ${rgba(accent, 0.28)}`,
                      opacity: itemSpring,
                      transform: `translateY(${(1 - itemSpring) * 16}px)`,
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
              }
            )}
          </div>
        </div>
      </div>
    </SceneFrame>
  );
};
