import { createHash, randomUUID } from "node:crypto";
import { link, mkdir, readFile, readdir, rename, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import { basename, extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { pulsePath, pulseMiddleware } from "./v4-report-pulse.mjs";
import { columnsPath, columnsMiddleware } from "./v4-columns.mjs";
import { researchPickPath, researchPickMiddleware } from "./v4-research-pick.mjs";
import { commentaryPath, performanceCommentaryMiddleware } from "./v4-performance-commentary.mjs";
import { replaysPath, replaysMiddleware } from "./v4-replays.mjs";

const prefix = "/v4/";
const bookmarkRoot = new URL("../packages/tradingagents/forecast_lab/web/", import.meta.url);
const researchBookmarks = new Map([
  ["/research", "workspace-bookmark.html"], ["/research/", "workspace-bookmark.html"],
  ["/research/index.html", "workspace-bookmark.html"],
  ["/research/workspace-bookmark.js", "workspace-bookmark.js"],
]);
const rootIcons = new Map([
  ["/favicon.svg", "favicon.svg"],
  ["/icon.svg", "favicon.svg"],
  ["/favicon.ico", "gant-192.png"],
  ["/apple-touch-icon.png", "apple-touch-icon.png"],
  ["/apple-touch-icon-precomposed.png", "apple-touch-icon.png"],
]);
const assetName = /^[\w.-]+-[\w-]{8,}\.(?:js|css|svg|png|webp|avif|woff2)$/;
const releaseId = /^[a-f0-9]{64}$/;
const shareManifest = "market-share.json";
const sharePathPattern = /^\/v4\/market-insights(?:\/\d{4}-\d{2}-\d{2}\/[a-z0-9-]+)?\/?$/;
const publicOrigin = "https://lab.daehun.app";
const faviconLink = /href="\/v4\/favicon\.svg(\?v=[\w-]+)?"/;
const installFiles = new Set([
  "index.html", "favicon.svg", "gant.webmanifest", "gant-sw.js", "apple-touch-icon.png",
  "gant-192.png", "gant-512.png", "gant-maskable-192.png", "gant-maskable-512.png",
]);
const mimeTypes = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json",
  ".png": "image/png", ".webp": "image/webp", ".avif": "image/avif", ".woff2": "font/woff2",
};
const securityHeaders = {
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "SAMEORIGIN",
  "Referrer-Policy": "no-referrer",
  "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; worker-src 'self'; manifest-src 'self'; frame-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'",
};

function shellAssets(html) {
  if (!html.includes('name="forecast-console-access" content="public-readonly"')
      || !html.includes('href="/v4/gant.webmanifest"') || !faviconLink.test(html)) {
    throw Error("Expected the public /v4/ shell. Build with npm run build:v4.");
  }
  const links = [...html.matchAll(/(?:src|href)="\/v4\/assets\/([^"]+)"/g)].map(match => match[1]);
  if (!links.some(name => name.endsWith(".js")) || !links.some(name => name.endsWith(".css"))
      || !links.every(name => assetName.test(name))) throw Error("Invalid v4 shell assets");
  return links;
}

function escapeHtml(value) {
  return value.replaceAll("&", "&amp;").replaceAll('"', "&quot;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

function shareHtml(shell, page) {
  const url = escapeHtml(publicOrigin + page.path);
  const title = escapeHtml(page.title);
  const description = escapeHtml(page.description);
  const iconVersion = shell.match(faviconLink)?.[1] ?? "";
  const metadata = [
    '<link rel="canonical" href="' + url + '">',
    '<meta name="description" content="' + description + '">',
    '<meta property="og:site_name" content="GANT">',
    '<meta property="og:locale" content="ko_KR">',
    '<meta property="og:type" content="' + (page.path === "/v4/market-insights" ? "website" : "article") + '">',
    '<meta property="og:title" content="' + title + '">',
    '<meta property="og:description" content="' + description + '">',
    '<meta property="og:url" content="' + url + '">',
    '<meta property="og:image" content="' + publicOrigin + '/v4/gant-512.png' + iconVersion + '">',
    '<meta property="og:image:type" content="image/png">',
    '<meta property="og:image:width" content="512">',
    '<meta property="og:image:height" content="512">',
    '<meta property="og:image:alt" content="GANT">',
  ].join("\n");
  return shell.replace(/<title>[^<]*<\/title>/i, () => "<title>" + title + "</title>")
    .replace(/<meta\s+name="description"[^>]*>/i, "")
    .replace("</head>", () => metadata + "\n</head>");
}

async function putImmutable(file, bytes) {
  const pending = file + "." + randomUUID();
  try {
    await writeFile(pending, bytes, { flag: "wx" });
    // Link only the completed file. Interrupted writes never occupy an immutable URL.
    try {
      await link(pending, file);
    } catch (error) {
      if (error.code !== "EEXIST") throw error;
      if (!(await readFile(file)).equals(bytes)) throw Error("Release file collision at " + basename(file));
    }
  } finally {
    await rm(pending, { force: true });
  }
}

export async function activate(runtime, revision) {
  if (!releaseId.test(revision)) throw Error("Invalid release id");
  const shell = await readFile(join(runtime, "releases", revision, "index.html"), "utf8");
  for (const asset of shellAssets(shell)) await readFile(join(runtime, "assets", asset));
  const pointer = join(runtime, "current");
  const pending = pointer + "." + randomUUID();
  await writeFile(pending, revision, { flag: "wx" });
  await rename(pending, pointer);
}

export async function publish(runtime, dist) {
  const files = new Map();
  for (const name of installFiles) files.set(name, await readFile(join(dist, name)));
  const shareBytes = await readFile(join(dist, shareManifest));
  const pages = JSON.parse(shareBytes.toString());
  if (!Array.isArray(pages) || !pages.some(page => page.path === "/v4/market-insights")
      || !pages.every(page => sharePathPattern.test(page.path) && typeof page.title === "string" && typeof page.description === "string")) {
    throw Error("Invalid market insight share metadata");
  }
  files.set(shareManifest, shareBytes);
  const links = shellAssets(files.get("index.html").toString());
  const manifest = JSON.parse(files.get("gant.webmanifest"));
  if (manifest.id !== prefix || manifest.scope !== prefix || manifest.start_url !== "/v4/#/dashboard"
      || !manifest.icons.every(icon => /^\/v4\/gant-(?:maskable-)?(?:192|512)\.png(?:\?v=[\w-]+)?$/.test(icon.src))) {
    throw Error("Invalid v4 install scope");
  }
  await mkdir(join(runtime, "assets"), { recursive: true });
  const assets = await readdir(join(dist, "assets"));
  if (!links.every(name => assets.includes(name))) throw Error("Missing assets for the v4 shell");
  for (const name of assets) {
    if (!assetName.test(name)) throw Error("Unexpected build asset " + name);
    await putImmutable(join(runtime, "assets", name), await readFile(join(dist, "assets", name)));
  }
  const hash = createHash("sha256");
  for (const [name, bytes] of files) hash.update(name).update(createHash("sha256").update(bytes).digest());
  const revision = hash.digest("hex");
  const release = join(runtime, "releases", revision);
  await mkdir(release, { recursive: true });
  for (const [name, bytes] of files) await putImmutable(join(release, name), bytes);
  await activate(runtime, revision);
  return revision;
}

export function previewServer(runtime, readPulse, columnOptions, readResearchPick, fetchCommentary, readReplays) {
  const servePulse = pulseMiddleware(readPulse);
  const serveColumns = columnsMiddleware(columnOptions);
  const serveResearchPick = researchPickMiddleware(readResearchPick);
  const serveCommentary = performanceCommentaryMiddleware(fetchCommentary);
  const serveReplays = replaysMiddleware(readReplays);
  const server = createServer(async (req, res) => {
    res.setHeaders(new Headers(securityHeaders));
    res.setHeader("Cache-Control", "no-store");
    const stop = (code) => { res.writeHead(code); res.end(); };
    const path = req.url.split("?", 1)[0];
    if (path === commentaryPath) return serveCommentary(req, res);
    if (path === replaysPath) return serveReplays(req, res);
    if (req.method !== "GET" && req.method !== "HEAD") {
      res.setHeader("Allow", "GET, HEAD");
      return stop(405);
    }
    const search = req.url.slice(path.length);
    if (path === "/" || path === "/index.html") {
      // Omitting the fragment lets the browser carry the original hash route to v4.
      res.setHeader("Location", prefix + search);
      return stop(307);
    }
    if (path === pulsePath) return servePulse(req, res);
    if (path === researchPickPath) return serveResearchPick(req, res);
    if (path === columnsPath || path.startsWith(columnsPath + "/")) return serveColumns(req, res);
    if (path === "/v4") { res.setHeader("Location", prefix + search); return stop(308); }
    const bookmark = researchBookmarks.get(path);
    if (bookmark === "workspace-bookmark.html") {
      const match = /^\?case=([1-9]\d{0,15})$/.exec(search);
      if (match) { res.setHeader("Location", prefix + "#/research/" + match[1]); return stop(307); }
    }
    const icon = rootIcons.get(path);
    if (!bookmark && !icon && !path.startsWith(prefix)) return stop(404);
    const sharePath = sharePathPattern.test(path) ? path.replace(/\/$/, "") : null;
    const relative = sharePath ? "index.html" : bookmark || icon || path.slice(prefix.length) || "index.html";
    const asset = relative.startsWith("assets/") && assetName.test(relative.slice(7));
    if (!bookmark && !asset && !installFiles.has(relative)) return stop(404);
    try {
      let file, share;
      if (bookmark) {
        // This navigation shim translates legacy #results and #observe in the browser.
        file = new URL(bookmark, bookmarkRoot);
      } else if (asset) {
        file = join(runtime, relative);
      } else {
        const revision = await readFile(join(runtime, "current"), "utf8");
        if (!releaseId.test(revision)) return stop(503);
        const release = join(runtime, "releases", revision);
        if (sharePath) {
          const pages = JSON.parse(await readFile(join(release, shareManifest), "utf8"));
          share = pages.find(page => page.path === sharePath);
          if (!share) return stop(404);
        }
        file = join(release, relative);
      }
      let bytes = await readFile(file);
      if (share) bytes = Buffer.from(shareHtml(bytes.toString("utf8"), share));
      res.setHeader("Content-Type", mimeTypes[extname(relative)]);
      res.setHeader("Content-Length", bytes.length);
      res.setHeader("Cache-Control", asset ? "public, max-age=31536000, immutable" : "no-cache");
      if (relative === "gant-sw.js") res.setHeader("Service-Worker-Allowed", prefix);
      res.writeHead(200);
      res.end(req.method === "HEAD" ? undefined : bytes);
    } catch (error) {
      if (error.code !== "ENOENT") console.error(error);
      stop(asset && error.code === "ENOENT" ? 404 : 503);
    }
  });
  server.once("close", serveColumns.close);
  return server;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const runtime = join(process.env.LOCALAPPDATA, "TradingAgentsV4", "web");
  const [command, argument] = process.argv.slice(2);
  if (command === "serve") {
    previewServer(runtime).listen(8035, "127.0.0.1", () => console.log("GANT v4 at http://127.0.0.1:8035/v4/"));
  } else if (command === "publish" && argument) {
    console.log("Published", await publish(runtime, resolve(argument)));
  } else if (command === "activate" && argument) {
    await activate(runtime, argument);
    console.log("Activated", argument);
  } else {
    throw Error("Usage: node scripts/v4-preview.mjs publish <dist> | activate <release-id> | serve");
  }
}
