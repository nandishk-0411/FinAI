import { useCallback, useEffect, useState } from "react";
import type { Role } from "./api";

/** Hash routes keep the server simple (no SPA fallback needed) and make every portal page a real
 *  history entry: refresh reopens the same page, Back and Forward move between portal pages. */
const read = () => {
  const h = window.location.hash.replace(/^#/, "");
  return h.startsWith("/") ? h : "/";
};
export function useRoute(): [string, (path: string, replace?: boolean) => void] {
  const [path, setPath] = useState(read);
  useEffect(() => {
    const on = () => setPath(read());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const go = useCallback((p: string, replace = false) => {
    if (read() === p) return;
    if (replace) window.history.replaceState(null, "", `#${p}`);
    else window.history.pushState(null, "", `#${p}`);
    setPath(p); // pushState/replaceState do not fire hashchange
  }, []);
  return [path, go];
}

export const HOME: Record<Role, string> = { owner: "/files", officer: "/inbox", manager: "/console" };
/** Which role's portal a path belongs to (null for shared pages and the public door). */
export function portalOf(path: string): Role | null {
  const root = path.split("/")[1];
  return root === "files" ? "owner" : root === "inbox" ? "officer" : root === "console" ? "manager" : null;
}
export const caseId = (path: string): string | null => {
  const m = /^\/(?:files|inbox)\/([A-Za-z0-9_-]{1,64})$/.exec(path);
  return m ? m[1] : null;
};
