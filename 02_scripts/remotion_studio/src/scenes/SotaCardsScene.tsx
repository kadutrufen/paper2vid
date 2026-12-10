import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { HighlightedText } from "../components/HighlightedText";
import { KickerBadge, SceneFrame } from "../components/SceneFrame";
import { SceneData } from "../types";
import { rgba, splitLabelDetail } from "../utils/color";

interface SotaCardsSceneProps {
  scene: SceneData;
  accent: string;
  secondary: string;
}

export const SotaCardsScene: React.FC<SotaCardsSceneProps> = ({ scene, accent, secondary }) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const headerSpring = spring({
    frame: Math.max(0, frame - 2),
    fps,
    config: { damping: 20, stiffness: 160, mass: 0.8 },
  });

  const cards = scene.bullets.length > 0 ? scene.bullets.slice(0, 4) : [scene.narration];
  const count = cards.length;
  const columns = count <= 3 ? count : 2;
  const slotFrames = Math.max(24, Math.floor((durationInFrames - 18) / count));
  const activeIdx = Math.min(count - 1, Math.floor(Math.max(0, frame - 10) / slotFrames));

  return (
    <SceneFrame>
      <div
        style={{
          marginBottom: 38,
          opacity: headerSpring,
          transform: `translateY(${(1 - headerSpring) * 18}px)`,
        }}
      >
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
          }}
        >
          <HighlightedText text={scene.headline} terms={scene.highlight_terms} accent={accent} />
        </h2>
        {scene.subheadline && (
          <p style={{ margin: "12px 0 0 0", fontSize: 23, color: "#94A3B8", maxWidth: 1220 }}>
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
        {cards.map((raw, idx) => {
          const delay = 10 + idx * 8;
          const enter = spring({
            frame: Math.max(0, frame - delay),
            fps,
            config: { damping: 17, stiffness: 135, mass: 0.85 },
          });
          const isFocused = idx === activeIdx;
          const cardProgress = interpolate(
            frame,
            [10 + idx * slotFrames, 10 + (idx + 1) * slotFrames],
            [0, 1],
            { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
          );
          const { label, detail } = splitLabelDetail(raw, `Pillar 0${idx + 1}`);
          const tint = idx % 2 === 0 ? accent : secondary;
          const tiltY = (1 - enter) * 10;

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
                  ? `linear-gradient(155deg, rgba(20, 30, 52, 0.92) 0%, rgba(12, 18, 32, 0.88) 100%)`
                  : "rgba(15, 23, 42, 0.68)",
                border: `1px solid ${isFocused ? rgba(tint, 0.52) : "rgba(255, 255, 255, 0.10)"}`,
                boxShadow: isFocused
                  ? `0 28px 65px rgba(0, 0, 0, 0.55), 0 0 42px ${rgba(tint, 0.16)}`
                  : "0 18px 42px rgba(0, 0, 0, 0.36)",
                backdropFilter: "blur(16px)",
                overflow: "hidden",
                opacity: enter,
                transform: `translateY(${(1 - enter) * 42 + (isFocused ? -6 : 0)}px) rotateY(${tiltY}deg)`,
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
                  opacity: isFocused ? 1 : 0.4,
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
                    width: `${cardProgress * 100}%`,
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
