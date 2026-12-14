import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { CameraMotionType, TransitionType } from "../types";
import {
  computeCameraTransform,
  easeOutCubic,
  easeOutExpo,
  TRANSITION_OVERLAP_FRAMES,
} from "../utils/beatSync";
import { rgba } from "../utils/color";

interface SceneFrameProps {
  children: React.ReactNode;
  centered?: boolean;
  sceneIndex?: number;
  contentDurationFrames?: number;
  isFirstScene?: boolean;
  isLastScene?: boolean;
  incomingTransition?: TransitionType;
  outgoingTransition?: TransitionType | null;
  cameraMotion?: CameraMotionType;
}

export const SceneFrame: React.FC<SceneFrameProps> = ({
  children,
  centered = false,
  sceneIndex = 0,
  contentDurationFrames,
  isFirstScene = false,
  isLastScene = false,
  incomingTransition = "cross_fade",
  outgoingTransition = null,
  cameraMotion = "slow_push",
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const slotDuration = contentDurationFrames ?? durationInFrames;

  // Frame 0 of the opening scene stays fully opaque so video thumbnails are immediately crisp.
  let enterOpacity = 1;
  let enterScale = 1;
  let enterX = 0;

  if (!isFirstScene) {
    switch (incomingTransition) {
      case "bloom_flash": {
        const op = easeOutExpo(frame, 0, 5);
        const mv = easeOutExpo(frame, 0, 10);
        enterOpacity = frame === 0 ? 0.18 : op;
        enterScale = 1.045 - 0.045 * mv;
        break;
      }
      case "zoom_push": {
        const op = easeOutExpo(frame, 0, 5);
        const mv = easeOutExpo(frame, 0, 11);
        enterOpacity = frame === 0 ? 0.12 : op;
        enterScale = 0.92 + 0.08 * mv;
        break;
      }
      case "slide_pan": {
        const op = easeOutExpo(frame, 0, 7);
        const mv = easeOutExpo(frame, 0, 11);
        enterOpacity = op;
        enterX = 96 * (1 - mv);
        break;
      }
      case "cross_fade":
      default: {
        const op = easeOutCubic(frame, 0, 9);
        enterOpacity = op;
        enterScale = 0.985 + 0.015 * op;
        break;
      }
    }
  }

  let exitOpacity = 1;
  let exitScale = 1;
  let exitX = 0;
  let exitY = 0;

  if (!isLastScene && outgoingTransition) {
    if (outgoingTransition === "bloom_flash" || outgoingTransition === "zoom_push") {
      // Snap outgoing opacity cleanly to 0 by cut +1f right behind the flash/push peak
      // so incoming top headlines never double-expose at +2f/+3f.
      const exitStart = Math.max(12, slotDuration - 2);
      const exitSpan = 3; // slotDuration - 2 -> slotDuration + 1
      const rawT = Math.max(0, Math.min(1, (frame - exitStart) / exitSpan));
      const p = rawT * rawT;
      exitOpacity = frame >= slotDuration + 1 ? 0 : 1 - p;
      exitScale = 1 + (outgoingTransition === "bloom_flash" ? 0.055 : 0.08) * rawT;
    } else {
      const exitStart = Math.max(12, slotDuration - 2);
      const exitSpan = 2 + TRANSITION_OVERLAP_FRAMES;
      const rawT = Math.max(0, Math.min(1, (frame - exitStart) / exitSpan));
      const p = rawT * rawT;
      exitOpacity = 1 - p;
      if (outgoingTransition === "slide_pan") {
        exitX = -96 * p;
      } else {
        exitY = -8 * p;
      }
    }
  }

  const cam = computeCameraTransform(cameraMotion, frame, slotDuration, sceneIndex, isLastScene);
  const totalOpacity = Math.max(0, Math.min(1, enterOpacity * exitOpacity));
  const totalScale = enterScale * exitScale * cam.scale;
  const totalX = enterX + exitX + cam.tx;
  const totalY = exitY + cam.ty;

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
        opacity: totalOpacity,
        transform: `translate3d(${totalX.toFixed(2)}px, ${totalY.toFixed(2)}px, 0) scale(${totalScale.toFixed(4)})`,
        transformOrigin: "center center",
        willChange: "transform, opacity",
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
  immediate?: boolean;
}

export const KickerBadge: React.FC<KickerBadgeProps> = ({
  label,
  accent,
  centered = false,
  immediate = false,
}) => {
  const frame = useCurrentFrame();
  const pop = immediate ? 1 : easeOutExpo(frame, 0, 11);
  const ruleWidth = immediate ? 72 : 72 * easeOutExpo(frame, 3, 18);

  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: centered ? "center" : "flex-start",
        gap: 14,
        marginBottom: 16,
        opacity: pop,
        transform: `translateY(${((1 - pop) * 10).toFixed(2)}px)`,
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
