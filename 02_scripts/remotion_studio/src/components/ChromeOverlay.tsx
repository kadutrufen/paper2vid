import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { SceneTiming } from "../types";
import { rgba } from "../utils/color";

interface ChromeOverlayProps {
  title: string;
  authorsShort: string;
  year: number;
  accent: string;
  scenes: SceneTiming[];
  activeSceneIndex: number;
  isTitleCard: boolean;
}

export const ChromeOverlay: React.FC<ChromeOverlayProps> = ({
  title,
  authorsShort,
  year,
  accent,
  scenes,
  activeSceneIndex,
  isTitleCard,
}) => {
  const frame = useCurrentFrame();
  const headerOpacity = isTitleCard ? 0.52 : 0.96;
  const shortTitle = title.length > 68 ? `${title.slice(0, 65)}...` : title;
  const pulse = 0.65 + 0.35 * Math.sin(frame * 0.14);

  return (
    <div
      style={{
        position: "absolute",
        inset: 0,
        pointerEvents: "none",
        zIndex: 30,
      }}
    >
      {/* Top segmented chapter progress rail */}
      <div
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          right: 0,
          display: "flex",
          gap: 6,
          padding: "0 0px",
          height: 4,
          backgroundColor: "rgba(15, 23, 42, 0.65)",
        }}
      >
        {scenes.map((scene, idx) => {
          const fill = interpolate(
            frame,
            [scene.start_frame, scene.end_frame],
            [0, 1],
            { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
          );
          const weight = Math.max(1, scene.duration_frames);
          return (
            <div
              key={scene.id}
              style={{
                flex: weight,
                height: "100%",
                backgroundColor: "rgba(255, 255, 255, 0.08)",
                overflow: "hidden",
              }}
            >
              <div
                style={{
                  width: `${fill * 100}%`,
                  height: "100%",
                  background:
                    idx === activeSceneIndex
                      ? `linear-gradient(90deg, ${rgba(accent, 0.85)}, ${accent})`
                      : rgba(accent, 0.55),
                  boxShadow:
                    idx === activeSceneIndex ? `0 0 12px ${rgba(accent, 0.9)}` : "none",
                }}
              />
            </div>
          );
        })}
      </div>

      {/* Minimal top telemetry bar */}
      <div
        style={{
          position: "absolute",
          top: 24,
          left: 64,
          right: 64,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          opacity: headerOpacity,
        }}
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 12,
          }}
        >
          <div
            style={{
              width: 8,
              height: 8,
              borderRadius: "50%",
              backgroundColor: accent,
              opacity: pulse,
              boxShadow: `0 0 10px ${accent}`,
            }}
          />
          <span
            className="font-mono uppercase"
            style={{
              fontSize: 13,
              letterSpacing: "0.16em",
              color: "#CBD5E1",
              fontWeight: 500,
            }}
          >
            {shortTitle}
          </span>
        </div>

        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 14,
          }}
        >
          <span
            className="font-mono"
            style={{
              fontSize: 13,
              color: "#94A3B8",
              letterSpacing: "0.06em",
            }}
          >
            {authorsShort} · {year}
          </span>
          <div
            className="font-mono"
            style={{
              fontSize: 12,
              fontWeight: 600,
              letterSpacing: "0.14em",
              color: accent,
              padding: "5px 11px",
              borderRadius: 999,
              backgroundColor: rgba(accent, 0.1),
              border: `1px solid ${rgba(accent, 0.28)}`,
            }}
          >
            {String(activeSceneIndex + 1).padStart(2, "0")} /{" "}
            {String(scenes.length).padStart(2, "0")}
          </div>
        </div>
      </div>

      {/* Subtle studio corner bracket hairlines */}
      <div
        style={{
          position: "absolute",
          top: 66,
          left: 64,
          right: 64,
          height: 1,
          background:
            "linear-gradient(90deg, rgba(255,255,255,0.10) 0%, rgba(255,255,255,0.03) 50%, rgba(255,255,255,0.10) 100%)",
          opacity: isTitleCard ? 0 : 1,
        }}
      />
    </div>
  );
};
