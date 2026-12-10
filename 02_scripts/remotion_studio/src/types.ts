export type SceneTemplate =
  | "title_card"
  | "sota_cards"
  | "gap_split"
  | "figure_spotlight"
  | "key_metrics"
  | "outro";

export interface MetricItem {
  label: string;
  value: string;
  delta?: string | null;
  context?: string | null;
}

export interface SceneData {
  id: string;
  template: SceneTemplate;
  kicker?: string | null;
  narration: string;
  headline: string;
  subheadline?: string | null;
  bullets: string[];
  metrics: MetricItem[];
  figure_path?: string | null;
  figure_caption?: string | null;
  callout?: string | null;
  callout_point?: [number, number] | null;
  highlight_terms: string[];
  voice?: string | null;
  speed?: number | null;
  lang?: string | null;
}

export interface StoryboardData {
  title: string;
  authors_short: string;
  year: number;
  venue?: string | null;
  accent_color: string;
  secondary_color?: string;
  voice?: string;
  speed?: number;
  lang?: string | null;
  pronunciation_map?: Record<string, string>;
  scenes: SceneData[];
}

export interface WordTiming {
  word: string;
  scene_id: string;
  start_sec: number;
  end_sec: number;
  start_frame: number;
  end_frame: number;
  probability?: number;
}

export interface SceneTiming {
  id: string;
  index: number;
  template?: SceneTemplate;
  audio_file?: string;
  start_sec: number;
  end_sec: number;
  speech_start_sec: number;
  speech_end_sec: number;
  duration_sec: number;
  start_frame: number;
  end_frame: number;
  duration_frames: number;
  word_count?: number;
  words: WordTiming[];
}

export interface TimingData {
  fps: number;
  sample_rate: number;
  voice?: string;
  speed?: number;
  pause_sec: number;
  total_duration_sec: number;
  total_frames: number;
  audio_file: string;
  scenes: SceneTiming[];
  words: WordTiming[];
}

export interface SfxConfig {
  transition?: string | null;
  metricPop?: string | null;
}

export interface PaperExplainerProps {
  storyboard: StoryboardData;
  timing: TimingData;
  audioSrc?: string | null;
  sfx?: SfxConfig;
}
