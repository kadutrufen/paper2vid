import React, { useMemo } from "react";
import { Audio, Sequence, staticFile, useCurrentFrame } from "remotion";
import { HighlightedText } from "../components/HighlightedText";
import { KickerBadge, SceneFrame } from "../components/SceneFrame";
import { MetricItem, SceneData, SceneStageProps } from "../types";
import {
  easeOutBack,
  easeOutCubic,
  easeOutExpo,
  findHeadlineHighlightDelay,
  getBulletText,
  resolveBulletBeats,
  resolveOrderedBeats,
} from "../utils/beatSync";
import { rgba } from "../utils/color";

interface KeyMetricsSceneProps {
  scene: SceneData;
  stage: SceneStageProps;
  accent: string;
  secondary: string;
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
  const current = progress >= 1 ? target : target * Math.max(0, progress);
  const formatted = current.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
    useGrouping: hasCommas,
  });
  return `${prefix}${formatted}${suffix}`;
}

export const KeyMetricsScene: React.FC<KeyMetricsSceneProps> = ({
  scene,
  stage,
  accent,
  secondary,
}) => {
  const frame = useCurrentFrame();
  const contentDur = stage.contentDurationFrames;

  const headlineMove = easeOutExpo(frame, 2, 12);
  const subMove = easeOutExpo(frame, 5, 12);
  const headlineHighlightDelay = useMemo(
    () => findHeadlineHighlightDelay(scene.headline, scene.highlight_terms, stage.sceneTiming, 12),
    [scene.headline, scene.highlight_terms, stage.sceneTiming]
  );

  const metrics: MetricItem[] = useMemo(
    () =>
      scene.metrics.length > 0
        ? scene.metrics.slice(0, 4)
        : [{ label: "Result", value: "100%", delta: "Verified", context: scene.headline }],
    [scene.metrics, scene.headline]
  );
  const cols = metrics.length <= 3 ? metrics.length : 4;

  const metricBeats = useMemo(
    () =>
      resolveOrderedBeats(
        stage.sceneTiming,
        metrics.map((m, idx) => ({
          element: `metric[${idx + 1}]`,
          triggerWord: m.trigger_word,
          occurrence: m.trigger_occurrence,
        })),
        10,
        9
      ),
    [stage.sceneTiming, metrics]
  );

  const notes = useMemo(() => scene.bullets.slice(0, 3), [scene.bullets]);
  const noteBase = metricBeats.length > 0 ? metricBeats[metricBeats.length - 1].startFrame + 12 : 38;
  const noteBeats = useMemo(
    () => resolveBulletBeats(stage.sceneTiming, notes, "note", noteBase, 8),
    [stage.sceneTiming, notes, noteBase]
  );

  let activeMetricIdx = -1;
  for (let i = 0; i < metricBeats.length; i++) {
    if (frame >= metricBeats[i].startFrame) activeMetricIdx = i;
  }

  const metricPopSrc = stage.sfx?.metricPop;
  const cardTickSrc = stage.sfx?.cardTick;

  return (
    <SceneFrame
      sceneIndex={stage.sceneIndex}
      contentDurationFrames={contentDur}
      isFirstScene={stage.isFirstScene}
      isLastScene={stage.isLastScene}
      incomingTransition={stage.incomingTransition}
      outgoingTransition={stage.outgoingTransition}
      cameraMotion={stage.cameraMotion}
    >
      {metricPopSrc
        ? metricBeats.map((beat, idx) => {
            if (beat.startFrame >= contentDur) return null;
            return (
              <Sequence
                key={`metric_pop_${idx}`}
                from={beat.startFrame}
                durationInFrames={Math.min(10, Math.max(1, contentDur - beat.startFrame))}
                name={`sfx_metric_pop_${idx + 1}`}
              >
                <Audio src={resolveSfxUrl(metricPopSrc)} volume={0.13} />
              </Sequence>
            );
          })
        : null}

      {cardTickSrc
        ? noteBeats.map((beat, idx) => {
            if (beat.startFrame >= contentDur) return null;
            return (
              <Sequence
                key={`note_tick_${idx}`}
                from={beat.startFrame}
                durationInFrames={Math.min(6, Math.max(1, contentDur - beat.startFrame))}
                name={`sfx_note_tick_${idx + 1}`}
              >
                <Audio src={resolveSfxUrl(cardTickSrc)} volume={0.09} />
              </Sequence>
            );
          })
        : null}

      <div style={{ marginBottom: 42 }}>
        <KickerBadge label={scene.kicker || "KEY FINDINGS & METRICS"} accent={accent} />
        <h2
          style={{
            margin: 0,
            fontSize: 52,
            lineHeight: 1.12,
            fontWeight: 800,
            letterSpacing: "-0.026em",
            color: "#F8FAFC",
            opacity: headlineMove,
            transform: `translateY(${((1 - headlineMove) * 18).toFixed(2)}px)`,
          }}
        >
          <HighlightedText
            text={scene.headline}
            terms={scene.highlight_terms}
            accent={accent}
            delayFrames={headlineHighlightDelay}
          />
        </h2>
        {scene.subheadline && (
          <p
            style={{
              margin: "12px 0 0 0",
              fontSize: 23,
              color: "#94A3B8",
              opacity: subMove,
              transform: `translateY(${((1 - subMove) * 12).toFixed(2)}px)`,
            }}
          >
            {scene.subheadline}
          </p>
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
          const start = metricBeats[idx].startFrame;
          const visible = frame >= start;
          const op = easeOutCubic(frame, start, 6);
          const slam = easeOutBack(frame, start, 13, 1.05);
          const countProgress = easeOutExpo(frame, start, 22);
          const barTarget = 88 - idx * 6;
          const barWidth = visible ? 18 + (barTarget - 18) * easeOutExpo(frame, start + 3, 25) : 0;
          const isFocused = idx === activeMetricIdx;
          const tint = idx % 2 === 0 ? accent : secondary;
          const displayed = animateMetricValue(metric.value, countProgress);
          const valueFontSize =
            cols === 4
              ? metric.value.length >= 8
                ? 50
                : metric.value.length >= 6
                  ? 56
                  : 66
              : metric.value.length >= 8
                ? 66
                : 82;

          return (
            <div
              key={idx}
              style={{
                position: "relative",
                height: 390,
                padding: cols === 4 ? "34px 28px" : "42px 38px",
                borderRadius: 26,
                background: isFocused
                  ? "linear-gradient(160deg, rgba(22, 33, 56, 0.95) 0%, rgba(10, 15, 28, 0.9) 100%)"
                  : "linear-gradient(160deg, rgba(19, 28, 48, 0.86) 0%, rgba(10, 15, 28, 0.84) 100%)",
                border: `1px solid ${rgba(tint, isFocused ? 0.62 : 0.32)}`,
                boxShadow: isFocused
                  ? `0 28px 68px rgba(0, 0, 0, 0.56), 0 0 48px ${rgba(tint, 0.22)}`
                  : `0 24px 60px rgba(0, 0, 0, 0.48), 0 0 30px ${rgba(tint, 0.1)}`,
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
                overflow: "hidden",
                visibility: visible ? "visible" : "hidden",
                opacity: op,
                transform: `translateY(${((1 - slam) * 38).toFixed(2)}px) scale(${(0.92 + slam * 0.08).toFixed(4)})`,
              }}
            >
              {/* Top rim bar */}
              <div
                style={{
                  position: "absolute",
                  top: 0,
                  left: 0,
                  right: 0,
                  height: 3,
                  background: `linear-gradient(90deg, ${tint}, transparent 85%)`,
                  opacity: isFocused ? 1 : 0.42,
                }}
              />
              {/* Subtle top-right internal glow */}
              <div
                style={{
                  position: "absolute",
                  top: -60,
                  right: -60,
                  width: 210,
                  height: 210,
                  borderRadius: "50%",
                  background: `radial-gradient(circle, ${rgba(tint, isFocused ? 0.34 : 0.22)} 0%, transparent 72%)`,
                  pointerEvents: "none",
                }}
              />

              <div
                className="font-mono uppercase"
                style={{
                  fontSize: 13.5,
                  fontWeight: 600,
                  letterSpacing: "0.16em",
                  color: isFocused ? tint : "#94A3B8",
                }}
              >
                {metric.label}
              </div>

              <div>
                <div
                  className="font-mono"
                  style={{
                    fontSize: valueFontSize,
                    lineHeight: 1.0,
                    fontWeight: 700,
                    letterSpacing: "-0.04em",
                    color: "#FFFFFF",
                    textShadow: `0 0 36px ${rgba(tint, 0.48)}`,
                    whiteSpace: "nowrap",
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
                      width: `${barWidth.toFixed(1)}%`,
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

      {notes.length > 0 && (
        <div
          style={{
            marginTop: 22,
            display: "flex",
            justifyContent: "center",
            gap: 16,
            flexWrap: "wrap",
            minHeight: 46,
          }}
        >
          {notes.map((entry, idx) => {
            const start = noteBeats[idx].startFrame;
            const visible = frame >= start;
            const op = easeOutCubic(frame, start, 7);
            const move = easeOutExpo(frame, start, 12);
            return (
              <div
                key={idx}
                style={{
                  padding: "10px 20px",
                  borderRadius: 12,
                  fontSize: 17,
                  color: "#E2E8F0",
                  backgroundColor: "rgba(15, 23, 42, 0.78)",
                  border: `1px solid ${rgba(accent, 0.34)}`,
                  visibility: visible ? "visible" : "hidden",
                  opacity: op,
                  transform: `translateY(${((1 - move) * 14).toFixed(2)}px)`,
                }}
              >
                {getBulletText(entry)}
              </div>
            );
          })}
        </div>
      )}
    </SceneFrame>
  );
};
