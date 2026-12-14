import React, { useMemo } from "react";
import { Audio, Sequence, staticFile, useCurrentFrame } from "remotion";
import { HighlightedText } from "../components/HighlightedText";
import { KickerBadge, SceneFrame } from "../components/SceneFrame";
import { SceneData, SceneStageProps, StoryboardData } from "../types";
import {
  easeOutBack,
  easeOutCubic,
  easeOutExpo,
  getBulletText,
  resolveBulletBeats,
} from "../utils/beatSync";
import { rgba } from "../utils/color";

interface TitleCardSceneProps {
  scene: SceneData;
  storyboard: StoryboardData;
  stage: SceneStageProps;
  accent: string;
  secondary: string;
}

const WAVE_BARS = [0.35, 0.72, 0.52, 0.95, 0.64, 1.0, 0.48, 0.84, 0.42, 0.76, 0.58, 0.32];

function resolveSfxUrl(src: string): string {
  return /^(https?:|data:)/i.test(src) ? src : staticFile(src);
}

export const TitleCardScene: React.FC<TitleCardSceneProps> = ({
  scene,
  storyboard,
  stage,
  accent,
  secondary,
}) => {
  const frame = useCurrentFrame();
  const isOpener = stage.isFirstScene;

  // Frame 0 on the opening scene renders headline & kicker already legible for clean player thumbnails.
  const titleMove = isOpener ? 1 : easeOutExpo(frame, 3, 14);
  const subMove = isOpener ? 1 : easeOutExpo(frame, 8, 14);
  const dividerWidth = isOpener ? 180 + 80 * easeOutExpo(frame, 0, 22) : 260 * easeOutExpo(frame, 10, 20);
  const metaMove = isOpener ? easeOutCubic(frame, 0, 14) * 0.15 + 0.85 : easeOutExpo(frame, 14, 14);
  const metaSlide = isOpener ? 0 : (1 - easeOutExpo(frame, 14, 14)) * 18;

  const pills = scene.bullets.slice(0, 4);
  const pillBeats = useMemo(
    () => resolveBulletBeats(stage.sceneTiming, pills, "pill", 22, 6),
    [stage.sceneTiming, pills]
  );

  const orbitDeg = frame * 0.16;
  const headlineSize = scene.headline.length > 72 ? 54 : scene.headline.length > 48 ? 64 : 74;
  const kickerLabel =
    scene.kicker ||
    (storyboard.venue ? `${storyboard.venue} · ${storyboard.year}` : `RESEARCH BRIEFING · ${storyboard.year}`);
  const cardTickSrc = stage.sfx?.cardTick;

  return (
    <SceneFrame
      centered
      sceneIndex={stage.sceneIndex}
      contentDurationFrames={stage.contentDurationFrames}
      isFirstScene={stage.isFirstScene}
      isLastScene={stage.isLastScene}
      incomingTransition={stage.incomingTransition}
      outgoingTransition={stage.outgoingTransition}
      cameraMotion={stage.cameraMotion}
    >
      {cardTickSrc
        ? pillBeats.map((beat, idx) => {
            if (beat.startFrame >= stage.contentDurationFrames || beat.startFrame <= 0) return null;
            return (
              <Sequence
                key={`pill_tick_${idx}`}
                from={beat.startFrame}
                durationInFrames={Math.min(6, Math.max(1, stage.contentDurationFrames - beat.startFrame))}
                name={`sfx_pill_tick_${idx + 1}`}
              >
                <Audio src={resolveSfxUrl(cardTickSrc)} volume={0.08} />
              </Sequence>
            );
          })
        : null}

      {/* 2.5D orbital wireframe accent geometry */}
      <svg
        width="960"
        height="960"
        viewBox="0 0 960 960"
        style={{
          position: "absolute",
          top: "46%",
          left: "50%",
          transform: `translate(-50%, -50%) rotate(${orbitDeg.toFixed(2)}deg)`,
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
        <KickerBadge label={kickerLabel} accent={accent} centered immediate={isOpener} />

        <h1
          style={{
            margin: 0,
            fontSize: headlineSize,
            lineHeight: 1.07,
            fontWeight: 800,
            letterSpacing: "-0.032em",
            color: "#F8FAFC",
            textShadow: "0 16px 48px rgba(0, 0, 0, 0.55)",
            opacity: titleMove,
            transform: `translateY(${((1 - titleMove) * 28).toFixed(2)}px)`,
          }}
        >
          <HighlightedText
            text={scene.headline}
            terms={scene.highlight_terms}
            accent={accent}
            delayFrames={10}
            immediate={isOpener}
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
              opacity: subMove,
              transform: `translateY(${((1 - subMove) * 18).toFixed(2)}px)`,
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
            opacity: metaMove,
            transform: `translateY(${metaSlide.toFixed(2)}px)`,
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

        {/* Beat-synced quick overview pills (reserve vertical space cleanly when waiting) */}
        {pills.length > 0 && (
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              justifyContent: "center",
              gap: 12,
              marginTop: 24,
              minHeight: 36,
            }}
          >
            {pills.map((entry, idx) => {
              const start = pillBeats[idx].startFrame;
              const visible = frame >= start;
              const op = easeOutCubic(frame, start, 7);
              const pop = easeOutBack(frame, start, 12, 1.12);
              const isLatest =
                visible &&
                pillBeats.every((b, j) => j <= idx || frame < b.startFrame) &&
                Boolean(pillBeats[idx].triggerWord);
              return (
                <span
                  key={idx}
                  className="font-mono"
                  style={{
                    fontSize: 13,
                    fontWeight: isLatest ? 600 : 500,
                    color: isLatest ? "#FFFFFF" : "#E2E8F0",
                    padding: "7px 15px",
                    borderRadius: 999,
                    backgroundColor: isLatest ? rgba(accent, 0.2) : "rgba(30, 41, 59, 0.65)",
                    border: `1px solid ${isLatest ? rgba(accent, 0.65) : "rgba(255,255,255,0.12)"}`,
                    boxShadow: isLatest ? `0 0 18px ${rgba(accent, 0.28)}` : "none",
                    visibility: visible ? "visible" : "hidden",
                    opacity: op,
                    transform: `translateY(${((1 - pop) * 14).toFixed(2)}px) scale(${(0.92 + 0.08 * pop).toFixed(4)})`,
                  }}
                >
                  {getBulletText(entry)}
                </span>
              );
            })}
          </div>
        )}
      </div>
    </SceneFrame>
  );
};
