import { PaperExplainerProps } from "./types";

export const defaultPaperExplainerProps: PaperExplainerProps = {
  audioSrc: null,
  storyboard: {
    title: "Sparse Spectral Routing for Efficient Long-Context Reasoning",
    authors_short: "Preview Studio Mode",
    year: 2026,
    venue: "Paper2Vid Preview",
    accent_color: "#38BDF8",
    secondary_color: "#A78BFA",
    scenes: [
      {
        id: "intro",
        template: "title_card",
        headline: "Sparse Spectral Routing for Long-Context Reasoning",
        subheadline: "Cutting quadratic transformer latency while preserving global synthesis",
        narration: "Preview storyboard inside Remotion Studio.",
        bullets: ["State of the Art", "Research Gap", "Architecture", "Key Metrics"],
        metrics: [],
        highlight_terms: ["Sparse Spectral Routing"],
      },
    ],
  },
  timing: {
    fps: 30,
    sample_rate: 24000,
    pause_sec: 0.35,
    total_duration_sec: 5,
    total_frames: 150,
    audio_file: "",
    words: [
      { word: "Preview", scene_id: "intro", start_sec: 0.4, end_sec: 0.9, start_frame: 12, end_frame: 27 },
      { word: "storyboard", scene_id: "intro", start_sec: 0.9, end_sec: 1.6, start_frame: 27, end_frame: 48 },
      { word: "ready", scene_id: "intro", start_sec: 1.6, end_sec: 2.1, start_frame: 48, end_frame: 63 },
      { word: "for", scene_id: "intro", start_sec: 2.1, end_sec: 2.4, start_frame: 63, end_frame: 72 },
      { word: "rendering.", scene_id: "intro", start_sec: 2.4, end_sec: 3.1, start_frame: 72, end_frame: 93 },
    ],
    scenes: [
      {
        id: "intro",
        index: 0,
        template: "title_card",
        start_sec: 0,
        end_sec: 5,
        speech_start_sec: 0.4,
        speech_end_sec: 3.1,
        duration_sec: 5,
        start_frame: 0,
        end_frame: 150,
        duration_frames: 150,
        words: [
          { word: "Preview", scene_id: "intro", start_sec: 0.4, end_sec: 0.9, start_frame: 12, end_frame: 27 },
          { word: "storyboard", scene_id: "intro", start_sec: 0.9, end_sec: 1.6, start_frame: 27, end_frame: 48 },
          { word: "ready", scene_id: "intro", start_sec: 1.6, end_sec: 2.1, start_frame: 48, end_frame: 63 },
          { word: "for", scene_id: "intro", start_sec: 2.1, end_sec: 2.4, start_frame: 63, end_frame: 72 },
          { word: "rendering.", scene_id: "intro", start_sec: 2.4, end_sec: 3.1, start_frame: 72, end_frame: 93 },
        ],
      },
    ],
  },
};
