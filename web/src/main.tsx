import React from "react";
import ReactDOM from "react-dom/client";
import "@fontsource/inter-tight/latin-400.css";
import "@fontsource/inter-tight/latin-500.css";
import "@fontsource/inter-tight/latin-600.css";
import "@fontsource/instrument-serif/latin-400.css";
import "@fontsource/instrument-serif/latin-400-italic.css";
import "@fontsource/jetbrains-mono/latin-400.css";
import "@fontsource/jetbrains-mono/latin-500.css";
import "./index.css";
import "./door.css";
import App from "./App";
import { applyTheme } from "./theme";

applyTheme();

// A tab left open across a deployment asks for chunks that no longer exist: reload once for the new build.
window.addEventListener("vite:preloadError", (e) => {
  e.preventDefault();
  if (sessionStorage.getItem("kycbot:chunk-reload") !== "1") {
    sessionStorage.setItem("kycbot:chunk-reload", "1");
    location.reload();
  }
});
window.addEventListener("load", () => setTimeout(() => sessionStorage.removeItem("kycbot:chunk-reload"), 10000));

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
