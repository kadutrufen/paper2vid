import { BulletEntry, CameraMotionType, SceneData, SceneTiming, TransitionType } from "../types";

export const TRANSITION_OVERLAP_FRAMES = 5;
export const FINAL_HOLD_FRAMES = 15;

const SPLIT_RE = /[\s\u2014\u2013/]+/;
const EDGE_PUNCT_RE = /^[^a-z0-9%+.µμ<>=²-]+|[^a-z0-9%+.µμ<>=²-]+$/gi;
const MAJOR_SHIFT_TEMPLATES = new Set(["gap_split", "figure_spotlight", "key_metrics", "outro"]);

const loggedBeatKeys = new Set<string>();

export interface IndexedWordToken {
  norm: string;
  plain: string;
  raw: string;
  relFrame: number;
  absFrame: number;
}

export interface ResolvedBeat {
  element: string;
  triggerWord: string | null;
  occurrence: number;
  startFrame: number;
  absFrame: number;
  matched: boolean;
  matchedRaw: string;
}

export interface CameraTransformState {
  scale: number;
  tx: number;
  ty: number;
}

export function clamp01(t: number): number {
  if (t <= 0) return 0;
  if (t >= 1) return 1;
  return t;
}

/** Fast ease-out exponential strictly clamped to exact 0 before startFrame and exact 1 after settle. */
export function easeOutExpo(frame: number, startFrame: number, durationFrames: number): number {
  if (frame <= startFrame) return 0;
  if (durationFrames <= 0 || frame >= startFrame + durationFrames) return 1;
  const t = (frame - startFrame) / durationFrames;
  return 1 - Math.pow(2, -10 * t);
}

/** Smooth ease-out cubic strictly clamped to exact 0 and 1 outside [startFrame, startFrame + durationFrames]. */
export function easeOutCubic(frame: number, startFrame: number, durationFrames: number): number {
  if (frame <= startFrame) return 0;
  if (durationFrames <= 0 || frame >= startFrame + durationFrames) return 1;
  const t = (frame - startFrame) / durationFrames;
  return 1 - Math.pow(1 - t, 3);
}

/** Subtle overshoot pop curve strictly clamped to exact 0 at/before startFrame and exact 1 at/after settle. */
export function easeOutBack(
  frame: number,
  startFrame: number,
  durationFrames: number,
  overshoot = 1.05
): number {
  if (frame <= startFrame) return 0;
  if (durationFrames <= 0 || frame >= startFrame + durationFrames) return 1;
  const c1 = overshoot;
  const c3 = c1 + 1;
  const t = (frame - startFrame) / durationFrames;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
}

export function getBulletText(entry: BulletEntry): string {
  return typeof entry === "string" ? entry : entry.text;
}

export function getBulletTrigger(entry: BulletEntry): { word: string | null; occurrence: number } {
  if (typeof entry === "string") {
    return { word: null, occurrence: 1 };
  }
  const word = entry.trigger_word ? entry.trigger_word.trim() : "";
  const occ = entry.trigger_occurrence && entry.trigger_occurrence >= 1 ? Math.floor(entry.trigger_occurrence) : 1;
  return { word: word.length > 0 ? word : null, occurrence: occ };
}

export function normalizeBeatTokens(raw: string): string[] {
  const cleaned = raw.replace(/[’‘]/g, "'").trim().toLowerCase();
  if (!cleaned) return [];
  const tokens: string[] = [];
  for (const part of cleaned.split(SPLIT_RE)) {
    const stripped = part.replace(EDGE_PUNCT_RE, "").replace(/\.+$/, "");
    if (stripped.length > 0) {
      tokens.push(stripped);
    }
  }
  return tokens;
}

export function indexSceneWords(sceneTiming: SceneTiming): IndexedWordToken[] {
  const sceneStart = sceneTiming.start_frame;
  const indexed: IndexedWordToken[] = [];
  for (const w of sceneTiming.words || []) {
    const raw = String(w.word || "");
    const wStart = w.start_frame;
    const wEnd = Math.max(wStart + 1, w.end_frame);
    const parts = raw
      .replace(/[’‘]/g, "'")
      .trim()
      .split(SPLIT_RE)
      .filter((p) => p.length > 0);
    const totalChars = Math.max(1, parts.reduce((acc, p) => acc + p.length, 0));
    let cursor = 0;
    for (let i = 0; i < parts.length; i++) {
      const part = parts[i];
      const tok = part.toLowerCase().replace(EDGE_PUNCT_RE, "").replace(/\.+$/, "");
      if (tok.length > 0) {
        const frac = i === 0 ? 0 : cursor / totalChars;
        const absFrame = wStart + Math.round(frac * (wEnd - wStart));
        indexed.push({
          norm: tok,
          plain: tok.replace(/-/g, ""),
          raw,
          relFrame: Math.max(0, absFrame - sceneStart),
          absFrame,
        });
      }
      cursor += part.length;
    }
  }
  return indexed;
}

function logBeatOnce(sceneId: string, beat: ResolvedBeat): void {
  if (beat.element.startsWith("__")) return;
  const key = `${sceneId}::${beat.element}::${beat.triggerWord ?? ""}::${beat.startFrame}`;
  if (loggedBeatKeys.has(key)) return;
  loggedBeatKeys.add(key);
  if (beat.triggerWord && !beat.matched) {
    console.warn(
      `[beatSync] scene=${sceneId} ${beat.element}: trigger "${beat.triggerWord}" (occ=${beat.occurrence}) not found -> fallback rel=+${beat.startFrame} (abs=${beat.absFrame})`
    );
  } else if (beat.triggerWord) {
    console.log(
      `[beatSync] scene=${sceneId} ${beat.element}: "${beat.triggerWord}" -> rel=+${beat.startFrame} (abs=${beat.absFrame}, matched="${beat.matchedRaw}")`
    );
  }
}

export function resolveTriggerFrame(
  sceneTiming: SceneTiming,
  element: string,
  triggerWord: string | null | undefined,
  occurrence: number | null | undefined,
  fallbackRelFrame: number,
  preindexed?: IndexedWordToken[]
): ResolvedBeat {
  const maxRel = Math.max(0, sceneTiming.duration_frames - 8);
  const fb = Math.max(0, Math.min(maxRel, Math.round(fallbackRelFrame)));
  const occ = occurrence && occurrence >= 1 ? Math.floor(occurrence) : 1;
  const cleanedWord = triggerWord ? triggerWord.trim() : "";

  if (!cleanedWord) {
    return {
      element,
      triggerWord: null,
      occurrence: occ,
      startFrame: fb,
      absFrame: sceneTiming.start_frame + fb,
      matched: false,
      matchedRaw: "(stagger)",
    };
  }

  const query = normalizeBeatTokens(cleanedWord);
  if (query.length === 0) {
    return {
      element,
      triggerWord: cleanedWord,
      occurrence: occ,
      startFrame: fb,
      absFrame: sceneTiming.start_frame + fb,
      matched: false,
      matchedRaw: "(empty)",
    };
  }

  const indexed = preindexed ?? indexSceneWords(sceneTiming);
  const queryPlain = query.map((q) => q.replace(/-/g, ""));
  const qLen = query.length;
  const hits: Array<{ relFrame: number; absFrame: number; raw: string }> = [];

  for (const mode of ["norm", "plain"] as const) {
    const target = mode === "norm" ? query : queryPlain;
    for (let i = 0; i <= indexed.length - qLen; i++) {
      let ok = true;
      for (let k = 0; k < qLen; k++) {
        const val = mode === "norm" ? indexed[i + k].norm : indexed[i + k].plain;
        if (val !== target[k]) {
          ok = false;
          break;
        }
      }
      if (ok) {
        const rawSpan = indexed
          .slice(i, i + qLen)
          .map((t) => t.raw)
          .join(" ");
        hits.push({ relFrame: indexed[i].relFrame, absFrame: indexed[i].absFrame, raw: rawSpan });
      }
    }
    if (hits.length > 0) break;
  }

  // Secondary match collapsing whitespace inside a phrase against a single hyphenated token (e.g. "day ten" -> "Day-ten")
  if (hits.length === 0) {
    const joined = queryPlain.join("");
    for (const tok of indexed) {
      if (tok.plain === joined) {
        hits.push({ relFrame: tok.relFrame, absFrame: tok.absFrame, raw: tok.raw });
      }
    }
  }

  if (hits.length === 0) {
    const miss: ResolvedBeat = {
      element,
      triggerWord: cleanedWord,
      occurrence: occ,
      startFrame: fb,
      absFrame: sceneTiming.start_frame + fb,
      matched: false,
      matchedRaw: "MISS",
    };
    logBeatOnce(sceneTiming.id, miss);
    return miss;
  }

  const picked = hits[Math.min(occ, hits.length) - 1];
  const clampedRel = Math.max(0, Math.min(maxRel, picked.relFrame));
  const beat: ResolvedBeat = {
    element,
    triggerWord: cleanedWord,
    occurrence: occ,
    startFrame: clampedRel,
    absFrame: sceneTiming.start_frame + clampedRel,
    matched: true,
    matchedRaw: picked.raw,
  };
  logBeatOnce(sceneTiming.id, beat);
  return beat;
}

/** Resolve an ordered sequence of trigger cues, enforcing strictly staggered frames (no same-frame collisions). */
export function resolveOrderedBeats(
  sceneTiming: SceneTiming,
  items: Array<{ element: string; triggerWord?: string | null; occurrence?: number | null }>,
  baseDelay: number,
  fallbackStep: number,
  minStagger = 3
): ResolvedBeat[] {
  const indexed = indexSceneWords(sceneTiming);
  const maxRel = Math.max(0, sceneTiming.duration_frames - 8);
  const resolved: ResolvedBeat[] = [];
  let prevRel = -minStagger;

  for (let i = 0; i < items.length; i++) {
    const item = items[i];
    const fb = i === 0 ? baseDelay : Math.max(baseDelay + i * fallbackStep, prevRel + fallbackStep);
    const beat = resolveTriggerFrame(sceneTiming, item.element, item.triggerWord, item.occurrence, fb, indexed);
    if (beat.startFrame <= prevRel) {
      beat.startFrame = Math.min(maxRel, prevRel + minStagger);
      beat.absFrame = sceneTiming.start_frame + beat.startFrame;
    }
    prevRel = beat.startFrame;
    resolved.push(beat);
  }
  return resolved;
}

export function resolveBulletBeats(
  sceneTiming: SceneTiming,
  bullets: BulletEntry[],
  prefix: string,
  baseDelay: number,
  fallbackStep: number
): ResolvedBeat[] {
  return resolveOrderedBeats(
    sceneTiming,
    bullets.map((entry, idx) => {
      const trig = getBulletTrigger(entry);
      return {
        element: `${prefix}[${idx + 1}]`,
        triggerWord: trig.word,
        occurrence: trig.occurrence,
      };
    }),
    baseDelay,
    fallbackStep
  );
}

export function findHeadlineHighlightDelay(
  headline: string,
  highlightTerms: string[],
  sceneTiming: SceneTiming,
  fallbackDelay = 10,
  maxSyncWindow = 105
): number {
  const lowerHead = headline.toLowerCase();
  const indexed = indexSceneWords(sceneTiming);
  let earliest: number | null = null;
  for (const term of highlightTerms || []) {
    const trimmed = term.trim();
    if (trimmed.length < 2 || !lowerHead.includes(trimmed.toLowerCase())) continue;
    const hit = resolveTriggerFrame(sceneTiming, "__headline__", trimmed, 1, -1, indexed);
    if (hit.matched && hit.startFrame <= maxSyncWindow) {
      earliest = earliest === null ? hit.startFrame : Math.min(earliest, hit.startFrame);
    }
  }
  return earliest !== null ? earliest : fallbackDelay;
}

export function resolveSceneTransition(scene: SceneData | undefined, index: number): TransitionType {
  if (index === 0) return "cross_fade";
  if (scene?.transition) return scene.transition;
  if (scene && MAJOR_SHIFT_TEMPLATES.has(scene.template)) return "bloom_flash";
  return "slide_pan";
}

export function resolveCameraMotion(scene: SceneData | undefined): CameraMotionType {
  if (scene?.camera_motion) return scene.camera_motion;
  if (!scene) return "slow_push";
  switch (scene.template) {
    case "figure_spotlight":
      return "focus_zoom";
    case "sota_cards":
    case "gap_split":
      return "drift_pan";
    case "title_card":
    case "key_metrics":
    case "outro":
    default:
      return "slow_push";
  }
}

export function computeCameraTransform(
  motion: CameraMotionType,
  localFrame: number,
  contentDurationFrames: number,
  sceneIndex: number,
  isLastScene: boolean
): CameraTransformState {
  if (motion === "none") {
    return { scale: 1, tx: 0, ty: 0 };
  }
  const effectiveDuration = isLastScene
    ? Math.max(1, contentDurationFrames - FINAL_HOLD_FRAMES)
    : Math.max(1, contentDurationFrames);
  const t = clamp01(localFrame / effectiveDuration);

  switch (motion) {
    case "slow_push":
      return {
        scale: 1 + 0.026 * t,
        tx: 0,
        ty: -5 * t,
      };
    case "drift_pan": {
      const dir = sceneIndex % 2 === 0 ? 1 : -1;
      return {
        scale: 1.018,
        tx: dir * (-13 + 26 * t),
        ty: -2.5 * Math.sin(t * Math.PI),
      };
    }
    case "focus_zoom":
      return {
        scale: 1 + 0.014 * t,
        tx: 0,
        ty: -2.5 * t,
      };
  }
}
