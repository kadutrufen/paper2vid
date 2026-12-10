import React from "react";
import { AbsoluteFill, Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { rgba } from "../utils/color";

interface SceneFrameProps {
  children: React.ReactNode;
  centered?: boolean;
}

export const SceneFrame: React.FC<SceneFrameProps> = ({ children, centered = false }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();

  const enterOpacity = interpolate(frame, [0, 10], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });
  const exitStart = Math.max(12, durationInFrames - 9);
  const exitOpacity = interpolate(frame, [exitStart, durationInFrames], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.in(Easing.cubic),
  });
  const enterScale = interpolate(frame, [0, 14], [0.978, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });
  const exitShiftY = interpolate(frame, [exitStart, durationInFrames], [0, -10], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill
      style={{
        paddingTop: centered ? 84 : 104,
        paddingBottom: 168,
        paddingLeft: 84,
        paddingRight: 84,
        display: "flex",
        flexDirection: "column",
        justifyContent: centered ? "center" : "flex-start",
        alignItems: centered ? "center" : "stretch",
        opacity: Math.min(enterOpacity, exitOpacity),
        transform: `scale(${enterScale}) translateY(${exitShiftY}px)`,
      }}
    >
      {children}
    </AbsoluteFill>
  );
};

interface KickerBadgeProps {
  label: string;
  accent: string;
  centered?: boolean;
}

export const KickerBadge: React.FC<KickerBadgeProps> = ({ label, accent, centered = false }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const pop = spring({ frame, fps, config: { damping: 18, stiffness: 200, mass: 0.7 } });
  const ruleWidth = interpolate(frame, [4, 24], [0, 72], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });

  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: centered ? "center" : "flex-start",
        gap: 14,
        marginBottom: 16,
        opacity: pop,
        transform: `translateY(${(1 - pop) * 10}px)`,
      }}
    >
      <div
        className="font-mono uppercase"
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: 9,
          padding: "6px 14px",
          borderRadius: 999,
          fontSize: 13,
          fontWeight: 600,
          letterSpacing: "0.2em",
          color: accent,
          backgroundColor: rgba(accent, 0.12),
          border: `1px solid ${rgba(accent, 0.38)}`,
          boxShadow: `0 0 24px ${rgba(accent, 0.16)}`,
        }}
      >
        <span
          style={{
            width: 6,
            height: 6,
            borderRadius: "50%",
            backgroundColor: accent,
          }}
        />
        {label}
      </div>
      {!centered && (
        <div
          style={{
            width: ruleWidth,
            height: 2,
            borderRadius: 2,
            background: `linear-gradient(90deg, ${rgba(accent, 0.8)}, transparent)`,
          }}
        />
      )}
    </div>
  );
};
