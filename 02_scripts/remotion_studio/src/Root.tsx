import React from "react";
import { Composition } from "remotion";
import { defaultPaperExplainerProps } from "./defaultProps";
import { PaperExplainer } from "./PaperExplainer";
import "./styles.css";
import { PaperExplainerProps } from "./types";

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="PaperExplainer"
      component={PaperExplainer as React.FC<any>}
      width={1920}
      height={1080}
      fps={30}
      durationInFrames={150}
      defaultProps={defaultPaperExplainerProps}
      calculateMetadata={({ props }) => {
        const typed = props as unknown as PaperExplainerProps;
        const fps = typed?.timing?.fps || 30;
        const totalFrames = Math.max(1, Math.round(typed?.timing?.total_frames || 150));
        return {
          fps,
          durationInFrames: totalFrames,
          width: 1920,
          height: 1080,
        };
      }}
    />
  );
};
