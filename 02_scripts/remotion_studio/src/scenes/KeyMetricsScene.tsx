import React from "react";
import { Audio, Easing, interpolate, Sequence, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { HighlightedText } from "../components/HighlightedText";
import { KickerBadge, SceneFrame } from "../components/SceneFrame";
import { SceneData } from "../types";
import { rgba } from "../utils/color";

interface KeyMetricsSceneProps {
  scene: SceneData;
  accent: string;
  secondary: string;
  metricPopSrc?: string | null;
}

function resolveSfxUrl(src: string): string {
  return /^(https?:|data:)/i.test(src) ? src : staticFile(src);
}

function animateMetricValue(raw: string, progress: number): string {
  const match = raw.match(/^([^0-9\-+]*[+-]?)(\d[\d,]*(?:\.\d+)?)(.*)$/);
  if (!match) {
    return raw;
  }
  const [, prefix, numToken, suffix] = match;
  const hasCommas = numToken.includes(",");
  const decimalIdx = numToken.indexOf(".");
  const decimals = decimalIdx >= 0 ? numToken.length - decimalIdx - 1 : 0;
  const target = parseFloat(numToken.replace(/,/g, ""));
  if (Number.isNaN(target)) {
    return raw;
  }
  const current = target * progress;
  const formatted = current.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
    useGrouping: hasCommas,
  });
  return `${prefix}${formatted}${suffix}`;
}

export const KeyMetricsScene: React.FC<KeyMetricsSceneProps> = ({
  scene,
  accent,
  secondary,
  metricPopSrc,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const headerSpring = spring({
    frame,
    fps,
    config: { damping: 20, stiffness: 160, mass: 0.8 },
  });

  const metrics =
    scene.metrics.length > 0
      ? scene.metrics.slice(0, 4)
      : [{ label: "Result", value: "100%", delta: "Verified", context: scene.headline }];
  const cols = metrics.length <= 3 ? metrics.length : 4;

  return (
    <SceneFrame>
      {metricPopSrc
        ? metrics.map((_, idx) => {
            const delay = 10 + idx * 9;
            return (
              <Sequence
                key={`metric_pop_${idx}`}
                from={delay}
                durationInFrames={10}
                name={`sfx_metric_pop_${idx + 1}`}
              >
                <Audio src={resolveSfxUrl(metricPopSrc)} volume={0.15} />
              </Sequence>
            );
          })
        : null}
      <div
        style={{
          marginBottom: 42,
          opacity: headerSpring,
          transform: `translateY(${(1 - headerSpring) * 18}px)`,
        }}
      >
        <KickerBadge label={scene.kicker || "KEY FINDINGS & METRICS"} accent={accent} />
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
          flex: 1,
          display: "grid",
          gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`,
          gap: 26,
          alignItems: "center",
        }}
      >
        {metrics.map((metric, idx) => {
          const delay = 10 + idx * 9;
          const cardSpring = spring({
            frame: Math.max(0, frame - delay),
            fps,
            config: { damping: 16, stiffness: 135, mass: 0.85 },
          });
          const countProgress = interpolate(frame, [delay + 3, delay + 36], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
            easing: Easing.out(Easing.cubic),
          });
          const barWidth = interpolate(frame, [delay + 6, delay + 42], [0, 86 - idx * 6], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
            easing: Easing.out(Easing.cubic),
          });
          const tint = idx % 2 === 0 ? accent : secondary;
          const displayed = animateMetricValue(metric.value, countProgress);

          return (
            <div
              key={idx}
              style={{
                position: "relative",
                height: 390,
                padding: cols === 4 ? "34px 28px" : "42px 38px",
                borderRadius: 26,
                background:
                  "linear-gradient(160deg, rgba(19, 28, 48, 0.90) 0%, rgba(10, 15, 28, 0.86) 100%)",
                border: `1px solid ${rgba(tint, 0.36)}`,
                boxShadow: `0 28px 68px rgba(0, 0, 0, 0.52), 0 0 44px ${rgba(tint, 0.14)}`,
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
                overflow: "hidden",
                opacity: cardSpring,
                transform: `translateY(${(1 - cardSpring) * 44}px) scale(${0.94 + cardSpring * 0.06})`,
              }}
            >
              {/* Subtle top-right internal glow */}
              <div
                style={{
                  position: "absolute",
                  top: -60,
                  right: -60,
                  width: 210,
                  height: 210,
                  borderRadius: "50%",
                  background: `radial-gradient(circle, ${rgba(tint, 0.28)} 0%, transparent 72%)`,
                  pointerEvents: "none",
                }}
              />

              <div
                className="font-mono uppercase"
                style={{
                  fontSize: 13.5,
                  fontWeight: 600,
                  letterSpacing: "0.16em",
                  color: "#94A3B8",
                }}
              >
                {metric.label}
              </div>

              <div>
                <div
                  className="font-mono"
                  style={{
                    fontSize: cols === 4 ? 66 : 82,
                    lineHeight: 1.0,
                    fontWeight: 700,
                    letterSpacing: "-0.04em",
                    color: "#FFFFFF",
                    textShadow: `0 0 36px ${rgba(tint, 0.45)}`,
                  }}
                >
                  {displayed}
                </div>

                {metric.delta && (
                  <div
                    className="font-mono"
                    style={{
                      display: "inline-block",
                      marginTop: 18,
                      padding: "6px 13px",
                      borderRadius: 999,
                      fontSize: 14,
                      fontWeight: 700,
                      color: tint,
                      backgroundColor: rgba(tint, 0.15),
                      border: `1px solid ${rgba(tint, 0.42)}`,
                    }}
                  >
                    {metric.delta}
                  </div>
                )}
              </div>

              <div>
                <div
                  style={{
                    height: 5,
                    borderRadius: 999,
                    backgroundColor: "rgba(255, 255, 255, 0.08)",
                    overflow: "hidden",
                    marginBottom: 14,
                  }}
                >
                  <div
                    style={{
                      width: `${Math.max(25, barWidth)}%`,
                      height: "100%",
                      borderRadius: 999,
                      background: `linear-gradient(90deg, ${rgba(tint, 0.55)}, ${tint})`,
                      boxShadow: `0 0 14px ${rgba(tint, 0.85)}`,
                    }}
                  />
                </div>
                {metric.context && (
                  <div style={{ fontSize: 17.5, lineHeight: 1.4, color: "#CBD5E1" }}>
                    {metric.context}
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {scene.bullets.length > 0 && (
        <div
          style={{
            marginTop: 22,
            display: "flex",
            justifyContent: "center",
            gap: 16,
            flexWrap: "wrap",
          }}
        >
          {scene.bullets.slice(0, 3).map((note, idx) => (
            <div
              key={idx}
              style={{
                padding: "10px 18px",
                borderRadius: 12,
                fontSize: 17,
                color: "#E2E8F0",
                backgroundColor: "rgba(15, 23, 42, 0.72)",
                border: "1px solid rgba(255,255,255,0.1)",
              }}
            >
              {note}
            </div>
          ))}
        </div>
      )}
    </SceneFrame>
  );
};
