export const UNREAD = "[cannot read]";
const ACRO: Record<string, string> = { gstin: "GST number", pan: "Tax ID (PAN)" };
export const pretty = (n: string) => ACRO[n.toLowerCase()] ?? n.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

/** Hides engine names and algorithm jargon unless the officer turns on Technical Details. */
export const clean = (t: string, tech: boolean) =>
  tech ? t : t.replace(/\s*\((?:baseline_fallback|[^)]*TimesFM|[^)]*mod-36)[^)]*\)/gi, "").replace(/\s*\(mod-36\)/gi, "").replace(/ was mistyped or altered\./, " was mistyped or altered.");
