// Dark is the designed default; light is an opt-in for bright rooms. Stored per browser.
const KEY = "kycbot:theme";
export type Theme = "dark" | "light";
export const getTheme = (): Theme => (localStorage.getItem(KEY) === "light" ? "light" : "dark");
export const applyTheme = (t: Theme = getTheme()) => { document.documentElement.dataset.theme = t; };
export const setTheme = (t: Theme) => { localStorage.setItem(KEY, t); applyTheme(t); };
