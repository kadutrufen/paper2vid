import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { rgba } from "../utils/color";

interface HighlightedTextProps {
  text: string;
  terms: string[];
  accent: string;
  pill?: boolean;
  delayFrames?: number;
  immediate?: boolean;
}

function escapeRegex(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export const HighlightedText: React.FC<HighlightedTextProps> = ({
  text,
  terms,
  accent,
  pill = true,
  delayFrames = 10,
  immediate = false,
}) => {
  const frame = useCurrentFrame();
  const validTerms = (terms || [])
    .map((t) => t.trim())
    .filter((t) => t.length >= 2)
    .sort((a, b) => b.length - a.length);

  if (validTerms.length === 0) {
    return <>{text}</>;
  }

  const pattern = new RegExp(`(${validTerms.map(escapeRegex).join("|")})`, "gi");
  const segments = text.split(pattern);
  const lowerSet = new Set(validTerms.map((t) => t.toLowerCase()));

  const reveal = immediate
    ? 1
    : interpolate(frame, [delayFrames, delayFrames + 12], [0, 1], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });

  return (
    <>
      {segments.map((part, idx) => {
        if (!lowerSet.has(part.toLowerCase())) {
          return <React.Fragment key={idx}>{part}</React.Fragment>;
        }
        if (!pill) {
          return (
            <span
              key={idx}
              style={{
                color: accent,
                fontWeight: 700,
              }}
            >
              {part}
            </span>
          );
        }
        return (
          <span
            key={idx}
            style={{
              display: "inline-block",
              padding: "0.02em 0.26em",
              margin: "0 0.04em",
              borderRadius: "0.24em",
              color: "#FFFFFF",
              background: `linear-gradient(120deg, ${rgba(accent, 0.28 * reveal)}, ${rgba(accent, 0.14 * reveal)})`,
              border: `1px solid ${rgba(accent, 0.55 * reveal)}`,
              boxShadow: `0 0 24px ${rgba(accent, 0.22 * reveal)}`,
            }}
          >
            {part}
          </span>
        );
      })}
    </>
  );
};
