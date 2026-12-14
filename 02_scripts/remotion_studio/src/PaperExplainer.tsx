import React, { useMemo } from "react";
import { AbsoluteFill, Audio, Sequence, staticFile, useCurrentFrame } from "remotion";
import { BackgroundStage } from "./components/BackgroundStage";
import { CaptionBar } from "./components/CaptionBar";
import { ChromeOverlay } from "./components/ChromeOverlay";
import { FigureSpotlightScene } from "./scenes/FigureSpotlightScene";
import { GapSplitScene } from "./scenes/GapSplitScene";
import { KeyMetricsScene } from "./scenes/KeyMetricsScene";
import { OutroScene } from "./scenes/OutroScene";
import { SotaCardsScene } from "./scenes/SotaCardsScene";
import { TitleCardScene } from "./scenes/TitleCardScene";
import { PaperExplainerProps, SceneData, SceneStageProps } from "./types";
import {
  computeCameraTransform,
  easeOutCubic,
  easeOutExpo,
  resolveCameraMotion,
  resolveSceneTransition,
  TRANSITION_OVERLAP_FRAMES,
} from "./utils/beatSync";
import { rgba } from "./utils/color";

function resolveAudioUrl(src: string): string {
  if (/^(https?:|data:)/i.test(src)) {
    return src;
  }
  return staticFile(src);
}

/** Brief accent-tinted luminance flare + anamorphic sweep rendered beneath chrome and captions. */
const BloomFlashOverlay: React.FC<{ accent: string; secondary: string }> = ({ accent, secondary }) => {
  const frame = useCurrentFrame();
  const peakFrame = 3; // aligns directly with cut +0f..+1f handoff (from = start_frame - 3)
  const totalFrames = 11;

  let intensity = 0;
  if (frame >= 0 && frame < peakFrame) {
    intensity = easeOutCubic(frame, 0, peakFrame);
  } else if (frame === peakFrame || frame === peakFrame + 1) {
    intensity = frame === peakFrame ? 1 : 0.92;
  } else if (frame > peakFrame + 1 && frame < totalFrames) {
    intensity = 0.92 * (1 - easeOutExpo(frame, peakFrame + 1, totalFrames - (peakFrame + 1)));
  }
  if (intensity <= 0.001) {
    return null;
  }

  const streakScaleX = 0.72 + 0.42 * intensity;
  const haloScale = 0.88 + 0.24 * (1 - intensity);

  return (
    <AbsoluteFill
      style={{
        zIndex: 22,
        pointerEvents: "none",
        opacity: intensity,
      }}
    >
      {/* Soft top-mid vignette glow avoiding the bottom-third caption zone */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          background: `radial-gradient(ellipse 74% 58% at 50% 42%, ${rgba(accent, 0.34)} 0%, ${rgba(
            secondary,
            0.16
          )} 38%, rgba(10, 14, 23, 0) 76%)`,
          transform: `scale(${haloScale.toFixed(3)})`,
          mixBlendMode: "screen",
        }}
      />
      {/* Crisp anamorphic horizontal luminance flare */}
      <div
        style={{
          position: "absolute",
          left: "-10%",
          right: "-10%",
          top: "40%",
          height: 150,
          transform: `translateY(-50%) scaleX(${streakScaleX.toFixed(3)})`,
          background: `linear-gradient(90deg, transparent 0%, ${rgba(accent, 0.28)} 26%, rgba(241, 245, 249, 0.42) 50%, ${rgba(
            secondary,
            0.26
          )} 74%, transparent 100%)`,
          filter: "blur(34px)",
          mixBlendMode: "screen",
        }}
      />
      {/* Restrained full-canvas tint pulse capped to preserve caption contrast */}
      <div
        style={{
          position: "absolute",
          inset: 0,
          backgroundColor: rgba(accent, 0.075),
          maskImage: "linear-gradient(to bottom, black 0%, black 72%, transparent 94%)",
          WebkitMaskImage: "linear-gradient(to bottom, black 0%, black 72%, transparent 94%)",
        }}
      />
    </AbsoluteFill>
  );
};

const SceneRenderer: React.FC<{
  scene: SceneData;
  storyboard: PaperExplainerProps["storyboard"];
  stage: SceneStageProps;
  accent: string;
  secondary: string;
}> = ({ scene, storyboard, stage, accent, secondary }) => {
  switch (scene.template) {
    case "title_card":
      return (
        <TitleCardScene
          scene={scene}
          storyboard={storyboard}
          stage={stage}
          accent={accent}
          secondary={secondary}
        />
      );
    case "sota_cards":
      return <SotaCardsScene scene={scene} stage={stage} accent={accent} secondary={secondary} />;
    case "gap_split":
      return <GapSplitScene scene={scene} stage={stage} accent={accent} />;
    case "figure_spotlight":
      return <FigureSpotlightScene scene={scene} stage={stage} accent={accent} />;
    case "key_metrics":
      return <KeyMetricsScene scene={scene} stage={stage} accent={accent} secondary={secondary} />;
    case "outro":
      return (
        <OutroScene
          scene={scene}
          storyboard={storyboard}
          stage={stage}
          accent={accent}
          secondary={secondary}
        />
      );
    default:
      return <SotaCardsScene scene={scene} stage={stage} accent={accent} secondary={secondary} />;
  }
};

export const PaperExplainer: React.FC<PaperExplainerProps> = ({
  storyboard,
  timing,
  audioSrc,
  sfx,
}) => {
  const frame = useCurrentFrame();
  const accent = storyboard.accent_color || "#38BDF8";
  const secondary = storyboard.secondary_color || "#A78BFA";

  const sceneDefs = useMemo(() => {
    const map = new Map<string, SceneData>();
    for (const scene of storyboard.scenes) {
      map.set(scene.id, scene);
    }
    return map;
  }, [storyboard.scenes]);

  const activeSceneIndex = useMemo(() => {
    const idx = timing.scenes.findIndex((s) => frame >= s.start_frame && frame < s.end_frame);
    return idx >= 0 ? idx : Math.max(0, timing.scenes.length - 1);
  }, [frame, timing.scenes]);

  const activeTiming = timing.scenes[activeSceneIndex];
  const activeDef = activeTiming ? sceneDefs.get(activeTiming.id) : storyboard.scenes[0];
  const activeCam = activeTiming
    ? computeCameraTransform(
        resolveCameraMotion(activeDef),
        frame - activeTiming.start_frame,
        activeTiming.duration_frames,
        activeSceneIndex,
        activeSceneIndex === timing.scenes.length - 1
      )
    : { scale: 1, tx: 0, ty: 0 };

  const transitions = useMemo(
    () => timing.scenes.map((slot, idx) => resolveSceneTransition(sceneDefs.get(slot.id), idx)),
    [timing.scenes, sceneDefs]
  );

  return (
    <AbsoluteFill style={{ backgroundColor: "#0A0E17", overflow: "hidden" }}>
      <BackgroundStage
        accent={accent}
        secondary={secondary}
        sceneIndex={activeSceneIndex}
        cameraOffsetX={activeCam.tx}
        cameraOffsetY={activeCam.ty}
        cameraScale={activeCam.scale}
      />

      {audioSrc ? <Audio src={resolveAudioUrl(audioSrc)} /> : null}

      {/* Cut transition micro-SFX */}
      {timing.scenes.slice(1).map((slot, i) => {
        const sceneIdx = i + 1;
        const kind = transitions[sceneIdx];
        if (kind === "bloom_flash" && sfx?.bloomRiser) {
          return (
            <Sequence
              key={`sfx_bloom_${slot.id}`}
              from={Math.max(0, slot.start_frame - 4)}
              durationInFrames={14}
              name={`sfx_bloom_${slot.id}`}
            >
              <Audio src={resolveAudioUrl(sfx.bloomRiser)} volume={0.13} />
            </Sequence>
          );
        }
        if (sfx?.transition) {
          return (
            <Sequence
              key={`sfx_whoosh_${slot.id}`}
              from={Math.max(0, slot.start_frame - 3)}
              durationInFrames={14}
              name={`sfx_whoosh_${slot.id}`}
            >
              <Audio
                src={resolveAudioUrl(sfx.transition)}
                volume={kind === "cross_fade" ? 0.08 : 0.12}
              />
            </Sequence>
          );
        }
        return null;
      })}

      {/* Scene layers isolated inside zIndex 10 so newer scenes naturally stack above outgoing tails */}
      <AbsoluteFill style={{ zIndex: 10 }}>
        {timing.scenes.map((slot, idx) => {
          const scene = sceneDefs.get(slot.id);
          if (!scene) return null;
          const isFirst = idx === 0;
          const isLast = idx === timing.scenes.length - 1;
          const contentDur = Math.max(1, slot.duration_frames);
          const seqDur = contentDur + (isLast ? 0 : TRANSITION_OVERLAP_FRAMES);
          const stage: SceneStageProps = {
            sceneTiming: slot,
            sceneIndex: idx,
            contentDurationFrames: contentDur,
            isFirstScene: isFirst,
            isLastScene: isLast,
            incomingTransition: transitions[idx],
            outgoingTransition: isLast ? null : transitions[idx + 1],
            cameraMotion: resolveCameraMotion(scene),
            sfx,
          };
          return (
            <Sequence
              key={slot.id}
              from={slot.start_frame}
              durationInFrames={seqDur}
              name={`${slot.index + 1}_${scene.template}_${scene.id}`}
            >
              <SceneRenderer
                scene={scene}
                storyboard={storyboard}
                stage={stage}
                accent={accent}
                secondary={secondary}
              />
            </Sequence>
          );
        })}
      </AbsoluteFill>

      {/* Bloom-flash luminance bridge above scenes, beneath top chrome & bottom caption bar */}
      {timing.scenes.slice(1).map((slot, i) => {
        const sceneIdx = i + 1;
        if (transitions[sceneIdx] !== "bloom_flash") return null;
        return (
          <Sequence
            key={`fx_bloom_${slot.id}`}
            from={Math.max(0, slot.start_frame - 3)}
            durationInFrames={11}
            name={`fx_bloom_${slot.id}`}
          >
            <BloomFlashOverlay accent={accent} secondary={secondary} />
          </Sequence>
        );
      })}

      <AbsoluteFill style={{ zIndex: 30, pointerEvents: "none" }}>
        <ChromeOverlay
          title={storyboard.title}
          authorsShort={storyboard.authors_short}
          year={storyboard.year}
          accent={accent}
          scenes={timing.scenes}
          activeSceneIndex={activeSceneIndex}
          isTitleCard={activeDef?.template === "title_card"}
        />
      </AbsoluteFill>

      <CaptionBar scenes={timing.scenes} sceneDefs={sceneDefs} accent={accent} />
    </AbsoluteFill>
  );
};
