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
import { PaperExplainerProps, SceneData } from "./types";

function resolveAudioUrl(src: string): string {
  if (/^(https?:|data:)/i.test(src)) {
    return src;
  }
  return staticFile(src);
}

const SceneRenderer: React.FC<{
  scene: SceneData;
  storyboard: PaperExplainerProps["storyboard"];
  accent: string;
  secondary: string;
  metricPopSrc?: string | null;
}> = ({ scene, storyboard, accent, secondary, metricPopSrc }) => {
  switch (scene.template) {
    case "title_card":
      return (
        <TitleCardScene
          scene={scene}
          storyboard={storyboard}
          accent={accent}
          secondary={secondary}
        />
      );
    case "sota_cards":
      return <SotaCardsScene scene={scene} accent={accent} secondary={secondary} />;
    case "gap_split":
      return <GapSplitScene scene={scene} accent={accent} />;
    case "figure_spotlight":
      return <FigureSpotlightScene scene={scene} accent={accent} />;
    case "key_metrics":
      return (
        <KeyMetricsScene
          scene={scene}
          accent={accent}
          secondary={secondary}
          metricPopSrc={metricPopSrc}
        />
      );
    case "outro":
      return (
        <OutroScene
          scene={scene}
          storyboard={storyboard}
          accent={accent}
          secondary={secondary}
        />
      );
    default:
      return <SotaCardsScene scene={scene} accent={accent} secondary={secondary} />;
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

  return (
    <AbsoluteFill style={{ backgroundColor: "#0A0E17", overflow: "hidden" }}>
      <BackgroundStage accent={accent} secondary={secondary} sceneIndex={activeSceneIndex} />

      {audioSrc ? <Audio src={resolveAudioUrl(audioSrc)} /> : null}

      {sfx?.transition
        ? timing.scenes.slice(1).map((slot) => (
            <Sequence
              key={`sfx_whoosh_${slot.id}`}
              from={Math.max(0, slot.start_frame - 3)}
              durationInFrames={16}
              name={`sfx_whoosh_${slot.id}`}
            >
              <Audio src={resolveAudioUrl(sfx.transition!)} volume={0.14} />
            </Sequence>
          ))
        : null}

      {timing.scenes.map((slot) => {
        const scene = sceneDefs.get(slot.id);
        if (!scene) return null;
        return (
          <Sequence
            key={slot.id}
            from={slot.start_frame}
            durationInFrames={Math.max(1, slot.duration_frames)}
            name={`${slot.index + 1}_${scene.template}_${scene.id}`}
          >
            <SceneRenderer
              scene={scene}
              storyboard={storyboard}
              accent={accent}
              secondary={secondary}
              metricPopSrc={sfx?.metricPop}
            />
          </Sequence>
        );
      })}

      <ChromeOverlay
        title={storyboard.title}
        authorsShort={storyboard.authors_short}
        year={storyboard.year}
        accent={accent}
        scenes={timing.scenes}
        activeSceneIndex={activeSceneIndex}
        isTitleCard={activeDef?.template === "title_card"}
      />

      <CaptionBar scenes={timing.scenes} sceneDefs={sceneDefs} accent={accent} />
    </AbsoluteFill>
  );
};
