import React from "react";
import ReactDOM from "react-dom/client";
import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/plus-jakarta-sans/500.css";
import "@fontsource/plus-jakarta-sans/600.css";
import "@fontsource/plus-jakarta-sans/700.css";
import "@fontsource/plus-jakarta-sans/800.css";
import "./index.css";
import "./door.css";
import "./ds.css";
import App from "./App";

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
