import "./styles/base.css";
import "./styles/application-tokens.css";
import "./styles/console-workspace.css";
import "./styles/folio-workspace.css";
import "./styles/application-controls.css";
import "./styles/v4-theme.css";
import "./styles/columns.css";
import App from "./App.svelte";

import { isForecastLab, isV4Viewer } from "./lib/workspace";
import { marketPathParams } from "./lib/marketInsightPaths";

import { homeRoute } from "./lib/workspaceNavigation";

if (isForecastLab && !(isV4Viewer && marketPathParams(location.pathname)) && (!location.hash || location.hash === "#/")) {
  history.replaceState(history.state, "", "#" + homeRoute);
}

const target = document.getElementById("app");

if (target) {
  new App({ target });
}

if (isForecastLab && import.meta.env.PROD && "serviceWorker" in navigator) {
  const scope = import.meta.env.BASE_URL;
  navigator.serviceWorker.register(scope + "gant-sw.js", { scope, updateViaCache: "none" }).catch((error) => {
    console.warn("GANT 설치 등록 실패", error);
  });
} else if (!isForecastLab && import.meta.env.PROD && "serviceWorker" in navigator) {
  // The bundle filename changes per build. Older CDN entries for /sw.js
  // must not precache the previous dashboard on a fresh visit.
  const worker = new URL("/sw.js", location.origin);
  worker.searchParams.set("build", new URL(import.meta.url).pathname);
  window.addEventListener("load", () => {
    navigator.serviceWorker.register(worker, { updateViaCache: "none" }).catch((error) => {
      console.warn("Service worker registration failed", error);
    });
  });
}
