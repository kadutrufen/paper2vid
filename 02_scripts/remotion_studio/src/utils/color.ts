export function hexToRgb(hex: string): { r: number; g: number; b: number } {
  const cleaned = hex.replace("#", "").trim();
  if (!/^[0-9a-fA-F]{6}$/.test(cleaned)) {
    return { r: 56, g: 189, b: 248 };
  }
  return {
    r: parseInt(cleaned.slice(0, 2), 16),
    g: parseInt(cleaned.slice(2, 4), 16),
    b: parseInt(cleaned.slice(4, 6), 16),
  };
}

export function rgba(hex: string, alpha: number): string {
  const { r, g, b } = hexToRgb(hex);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

export function splitLabelDetail(bullet: string, fallbackLabel: string): { label: string; detail: string } {
  const colonIdx = bullet.indexOf(":");
  if (colonIdx > 1 && colonIdx <= 44) {
    return {
      label: bullet.slice(0, colonIdx).trim(),
      detail: bullet.slice(colonIdx + 1).trim(),
    };
  }
  const dashIdx = bullet.indexOf(" — ");
  if (dashIdx > 1 && dashIdx <= 44) {
    return {
      label: bullet.slice(0, dashIdx).trim(),
      detail: bullet.slice(dashIdx + 3).trim(),
    };
  }
  return { label: fallbackLabel, detail: bullet.trim() };
}

function stripEdgePunct(value: string): string {
  return value.toLowerCase().replace(/^[^a-z0-9%+.µμ<>]+|[^a-z0-9%+.µμ<>]+$/gi, "");
}

export function isWordHighlighted(word: string, highlightTerms: string[]): boolean {
  if (!highlightTerms || highlightTerms.length === 0) return false;
  const normWord = stripEdgePunct(word);
  if (normWord.length < 2) return false;
  const collapsedWord = normWord.replace(/[-–—]/g, "");
  const wordParts = normWord.split(/[-–—/]+/).map(stripEdgePunct).filter((p) => p.length >= 2);

  for (const term of highlightTerms) {
    const wholeTerm = stripEdgePunct(term);
    if (wholeTerm.length >= 2 && (wholeTerm === normWord || wholeTerm.replace(/[-–—]/g, "") === collapsedWord)) {
      return true;
    }
    const wsTokens = term.split(/\s+/).map(stripEdgePunct).filter((t) => t.length >= 2);
    for (const tok of wsTokens) {
      if (tok === normWord || tok.replace(/[-–—]/g, "") === collapsedWord) {
        return true;
      }
      if (!tok.includes("-") && wordParts.length > 1 && wordParts.includes(tok)) {
        return true;
      }
    }
  }
  return false;
}
