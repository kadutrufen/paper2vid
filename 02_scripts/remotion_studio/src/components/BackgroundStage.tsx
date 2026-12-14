import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { rgba } from "../utils/color";

interface BackgroundStageProps {
  accent: string;
  secondary: string;
  sceneIndex: number;
  cameraOffsetX?: number;
  cameraOffsetY?: number;
  cameraScale?: number;
}

const PARTICLES = Array.from({ length: 24 }, (_, i) => {
  const seedA = Math.sin(i * 12.9898 + 4.1414) * 43758.5453;
  const seedB = Math.sin(i * 78.233 + 1.7321) * 24634.6345;
  const rx = seedA - Math.floor(seedA);
  const ry = seedB - Math.floor(seedB);
  return {
    id: i,
    x: 5 + rx * 90,
    y: 6 + ry * 84,
    size: 2 + (i % 3) * 1.4,
    speed: 0.012 + (i % 5) * 0.004,
    phase: i * 0.9,
    useAccent: i % 3 !== 0,
  };
});

export const BackgroundStage: React.FC<BackgroundStageProps> = ({
  accent,
  secondary,
  sceneIndex,
  cameraOffsetX = 0,
  cameraOffsetY = 0,
  cameraScale = 1,
}) => {
  const frame = useCurrentFrame();

  const pxGridX = cameraOffsetX * 0.45;
  const pxGridY = cameraOffsetY * 0.45;
  const bgScale = 1 + (cameraScale - 1) * 0.55;
  const orb1X = 18 + Math.sin(frame * 0.008 + sceneIndex * 1.3) * 7 + cameraOffsetX * 0.08;
  const orb1Y = 20 + Math.cos(frame * 0.006 + sceneIndex * 0.8) * 6 + cameraOffsetY * 0.08;
  const orb2X = 82 + Math.cos(frame * 0.007 + sceneIndex * 1.1) * 7 - cameraOffsetX * 0.06;
  const orb2Y = 76 + Math.sin(frame * 0.009 + sceneIndex * 0.6) * 6 - cameraOffsetY * 0.06;
  const gridShiftY = (frame * 0.9) % 64;
  const flatShiftX = (frame * 0.22) % 80;

  return (
    <AbsoluteFill
      style={{
        background:
          "radial-gradient(circle at 50% 0%, #111a2e 0%, #0a0e17 58%, #060910 100%)",
        overflow: "hidden",
      }}
    >
      {/* Subtle architectural flat micro-grid */}
      <div
        style={{
          position: "absolute",
          inset: -80,
          backgroundImage: `
            linear-gradient(to right, rgba(148, 163, 184, 0.05) 1px, transparent 1px),
            linear-gradient(to bottom, rgba(148, 163, 184, 0.05) 1px, transparent 1px)
          `,
          backgroundSize: "80px 80px",
          transform: `translate3d(${-flatShiftX + pxGridX}px, ${pxGridY}px, 0) scale(${bgScale})`,
          maskImage:
            "radial-gradient(ellipse 85% 75% at 50% 45%, black 25%, transparent 100%)",
          WebkitMaskImage:
            "radial-gradient(ellipse 85% 75% at 50% 45%, black 25%, transparent 100%)",
        }}
      />

      {/* 2.5D receding perspective floor plane */}
      <div
        style={{
          position: "absolute",
          left: "-25%",
          right: "-25%",
          bottom: "-18%",
          height: "58%",
          perspective: "900px",
          pointerEvents: "none",
        }}
      >
        <div
          style={{
            width: "100%",
            height: "100%",
            transform: `rotateX(68deg) translate3d(${cameraOffsetX * 0.72}px, 0, 0)`,
            transformOrigin: "center bottom",
            backgroundImage: `
              linear-gradient(to right, ${rgba(accent, 0.14)} 1px, transparent 1px),
              linear-gradient(to bottom, ${rgba(accent, 0.11)} 1px, transparent 1px)
            `,
            backgroundSize: "64px 64px",
            backgroundPosition: `0px ${gridShiftY}px`,
            maskImage:
              "linear-gradient(to top, rgba(0,0,0,0.75) 0%, rgba(0,0,0,0.22) 55%, transparent 100%)",
            WebkitMaskImage:
              "linear-gradient(to top, rgba(0,0,0,0.75) 0%, rgba(0,0,0,0.22) 55%, transparent 100%)",
          }}
        />
      </div>

      {/* Primary radial glow */}
      <div
        style={{
          position: "absolute",
          width: 980,
          height: 980,
          left: `${orb1X}%`,
          top: `${orb1Y}%`,
          transform: "translate(-50%, -50%)",
          borderRadius: "50%",
          background: `radial-gradient(circle, ${rgba(accent, 0.2)} 0%, ${rgba(accent, 0.06)} 40%, transparent 72%)`,
        }}
      />

      {/* Secondary ambient glow */}
      <div
        style={{
          position: "absolute",
          width: 920,
          height: 920,
          left: `${orb2X}%`,
          top: `${orb2Y}%`,
          transform: "translate(-50%, -50%)",
          borderRadius: "50%",
          background: `radial-gradient(circle, ${rgba(secondary, 0.16)} 0%, ${rgba(secondary, 0.04)} 42%, transparent 72%)`,
        }}
      />

      {/* Deterministic ambient telemetry particles */}
      {PARTICLES.map((p) => {
        const dx = Math.sin(frame * p.speed + p.phase) * 14;
        const dy = Math.cos(frame * p.speed * 1.15 + p.phase) * 10;
        const opacity = 0.14 + 0.2 * (0.5 + 0.5 * Math.sin(frame * 0.03 + p.phase));
        const tint = p.useAccent ? accent : secondary;
        return (
          <div
            key={p.id}
            style={{
              position: "absolute",
              left: `${p.x}%`,
              top: `${p.y}%`,
              width: p.size,
              height: p.size,
              borderRadius: "50%",
              backgroundColor: rgba(tint, 0.9),
              boxShadow: `0 0 ${p.size * 4}px ${rgba(tint, 0.55)}`,
              opacity,
              transform: `translate3d(${dx + cameraOffsetX * 0.85}px, ${dy + cameraOffsetY * 0.85}px, 0)`,
            }}
          />
        );
      })}

      {/* Edge vignette for focus */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          background:
            "radial-gradient(ellipse 92% 88% at 50% 48%, transparent 56%, rgba(3, 6, 12, 0.72) 100%)",
          pointerEvents: "none",
        }}
      />
    </AbsoluteFill>
  );
};
