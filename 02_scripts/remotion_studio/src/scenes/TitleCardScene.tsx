import React from "react";
import { Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { HighlightedText } from "../components/HighlightedText";
import { KickerBadge, SceneFrame } from "../components/SceneFrame";
import { SceneData, StoryboardData } from "../types";
import { rgba } from "../utils/color";

interface TitleCardSceneProps {
  scene: SceneData;
  storyboard: StoryboardData;
  accent: string;
  secondary: string;
}

const WAVE_BARS = [0.35, 0.72, 0.52, 0.95, 0.64, 1.0, 0.48, 0.84, 0.42, 0.76, 0.58, 0.32];

export const TitleCardScene: React.FC<TitleCardSceneProps> = ({
  scene,
  storyboard,
  accent,
  secondary,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const titleSpring = spring({
    frame: Math.max(0, frame - 5),
    fps,
    config: { damping: 18, stiffness: 130, mass: 0.9 },
  });
  const subSpring = spring({
    frame: Math.max(0, frame - 14),
    fps,
    config: { damping: 20, stiffness: 140, mass: 0.85 },
  });
  const metaSpring = spring({
    frame: Math.max(0, frame - 22),
    fps,
    config: { damping: 18, stiffness: 150, mass: 0.8 },
  });

  const dividerWidth = interpolate(frame, [10, 34], [0, 260], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });
  const orbitDeg = frame * 0.16;
  const headlineSize = scene.headline.length > 72 ? 54 : scene.headline.length > 48 ? 64 : 74;
  const kickerLabel =
    scene.kicker || (storyboard.venue ? `${storyboard.venue} · ${storyboard.year}` : `RESEARCH BRIEFING · ${storyboard.year}`);

  return (
    <SceneFrame centered>
      {/* 2.5D orbital wireframe accent geometry */}
      <svg
        width="960"
        height="960"
        viewBox="0 0 960 960"
        style={{
          position: "absolute",
          top: "46%",
          left: "50%",
          transform: `translate(-50%, -50%) rotate(${orbitDeg}deg)`,
          opacity: 0.24,
          pointerEvents: "none",
        }}
      >
        <defs>
          <linearGradient id="ringGrad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor={accent} stopOpacity="0.85" />
            <stop offset="50%" stopColor={secondary} stopOpacity="0.2" />
            <stop offset="100%" stopColor={accent} stopOpacity="0.65" />
          </linearGradient>
        </defs>
        <circle cx="480" cy="480" r="340" fill="none" stroke="url(#ringGrad)" strokeWidth="1.25" strokeDasharray="8 10" />
        <circle cx="480" cy="480" r="430" fill="none" stroke="rgba(255,255,255,0.12)" strokeWidth="1" />
        <ellipse
          cx="480"
          cy="480"
          rx="420"
          ry="185"
          fill="none"
          stroke={rgba(accent, 0.35)}
          strokeWidth="1.2"
          transform="rotate(-24 480 480)"
        />
        <circle cx="820" cy="480" r="5" fill={accent} />
        <circle cx="140" cy="480" r="4" fill={secondary} />
      </svg>

      <div
        style={{
          position: "relative",
          zIndex: 2,
          maxWidth: 1400,
          textAlign: "center",
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
        }}
      >
        <KickerBadge label={kickerLabel} accent={accent} centered />

        <h1
          style={{
            margin: 0,
            fontSize: headlineSize,
            lineHeight: 1.07,
            fontWeight: 800,
            letterSpacing: "-0.032em",
            color: "#F8FAFC",
            textShadow: "0 16px 48px rgba(0, 0, 0, 0.55)",
            opacity: titleSpring,
            transform: `translateY(${(1 - titleSpring) * 34}px)`,
          }}
        >
          <HighlightedText
            text={scene.headline}
            terms={scene.highlight_terms}
            accent={accent}
            delayFrames={12}
          />
        </h1>

        {scene.subheadline && (
          <p
            style={{
              margin: "24px 0 0 0",
              maxWidth: 1020,
              fontSize: 27,
              lineHeight: 1.42,
              fontWeight: 400,
              color: "#CBD5E1",
              opacity: subSpring,
              transform: `translateY(${(1 - subSpring) * 20}px)`,
            }}
          >
            {scene.subheadline}
          </p>
        )}

        {/* Luminous divider rule */}
        <div
          style={{
            width: dividerWidth,
            height: 3,
            marginTop: 34,
            marginBottom: 30,
            borderRadius: 999,
            background: `linear-gradient(90deg, transparent, ${accent}, ${secondary}, transparent)`,
            boxShadow: `0 0 22px ${rgba(accent, 0.65)}`,
          }}
        />

        {/* Author + voice indicator glass pill */}
        <div
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 22,
            padding: "14px 28px",
            borderRadius: 16,
            backgroundColor: "rgba(15, 23, 42, 0.72)",
            border: "1px solid rgba(255, 255, 255, 0.14)",
            boxShadow: "0 20px 50px rgba(0, 0, 0, 0.45)",
            backdropFilter: "blur(14px)",
            opacity: metaSpring,
            transform: `translateY(${(1 - metaSpring) * 18}px)`,
          }}
        >
          <div style={{ textAlign: "left" }}>
            <div style={{ fontSize: 19, fontWeight: 600, color: "#F1F5F9" }}>
              {storyboard.authors_short}
            </div>
            <div
              className="font-mono"
              style={{ fontSize: 12, letterSpacing: "0.14em", color: "#94A3B8", marginTop: 2 }}
            >
              {storyboard.title.length > 56
                ? `${storyboard.title.slice(0, 53)}...`
                : storyboard.title}
            </div>
          </div>

          <div style={{ width: 1, height: 34, backgroundColor: "rgba(255,255,255,0.14)" }} />

          {/* Ambient equalizer visual */}
          <div style={{ display: "flex", alignItems: "center", gap: 4, height: 28 }}>
            {WAVE_BARS.map((base, idx) => {
              const h = 6 + base * 20 * (0.45 + 0.55 * Math.abs(Math.sin(frame * 0.16 + idx * 0.65)));
              return (
                <div
                  key={idx}
                  style={{
                    width: 3.5,
                    height: h,
                    borderRadius: 999,
                    background: `linear-gradient(180deg, ${accent}, ${secondary})`,
                    opacity: 0.85,
                  }}
                />
              );
            })}
          </div>
        </div>

        {/* Optional quick overview pills */}
        {scene.bullets.length > 0 && (
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              justifyContent: "center",
              gap: 12,
              marginTop: 24,
              opacity: metaSpring,
            }}
          >
            {scene.bullets.slice(0, 4).map((item, idx) => (
              <span
                key={idx}
                className="font-mono"
                style={{
                  fontSize: 13,
                  color: "#E2E8F0",
                  padding: "7px 14px",
                  borderRadius: 999,
                  backgroundColor: "rgba(30, 41, 59, 0.65)",
                  border: "1px solid rgba(255,255,255,0.1)",
                }}
              >
                {item}
              </span>
            ))}
          </div>
        )}
      </div>
    </SceneFrame>
  );
};
