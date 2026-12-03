import assert from "node:assert/strict";
import { mkdtemp, mkdir, copyFile, readFile, writeFile, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { basename, dirname, join, resolve } from "node:path";
import { once } from "node:events";
import { get } from "node:http";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import { fileURLToPath } from "node:url";
import { createServer } from "vite";
import { activate, previewServer, publish } from "../../../scripts/v4-preview.mjs";

test("v4 browser and installed app share a black launch surface", async t => {
  const root = new URL("../", import.meta.url);
  const vite = await createServer({
    root: fileURLToPath(root), mode: "v4", logLevel: "silent",
    server: { middlewareMode: true, hmr: false, preTransformRequests: false, watch: null },
  });
  t.after(() => vite.close());
  const shell = await readFile(new URL("index.html", root), "utf8");
  const html = await vite.transformIndexHtml("/v4/", shell);
  const manifest = JSON.parse(await readFile(new URL("v4-pwa/gant.webmanifest", root), "utf8"));
  const { homeRoute } = await vite.ssrLoadModule("/src/lib/workspaceNavigation.ts");

  assert.equal(homeRoute, "/dashboard");
  assert.equal(manifest.start_url, "/v4/#" + homeRoute);
  assert.equal(manifest.name, "GANT");
  assert.equal(manifest.short_name, "GANT");
  assert.match(html, /<title>GANT<\/title>/);
  assert.match(html, /<meta name="apple-mobile-web-app-title" content="GANT"/);
  assert.equal(manifest.background_color, "#000000");
  assert.equal(manifest.theme_color, manifest.background_color);
  assert.equal(html.match(/<meta name="theme-color" content="([^"]+)"/)?.[1], manifest.theme_color);
  assert.match(html, /<meta name="color-scheme" content="dark"/);
  assert.match(html, /href="\/v4\/gant\.webmanifest"/);
  const iconVersion = "?v=obsidian02";
  assert.ok(html.includes('href="/v4/favicon.svg' + iconVersion + '"'));
  assert.ok(html.includes('href="/v4/apple-touch-icon.png' + iconVersion + '"'));
  assert.deepEqual(manifest.icons.map(icon => icon.src), ["gant-192", "gant-512", "gant-maskable-192", "gant-maskable-512"]
    .map(name => "/v4/" + name + ".png" + iconVersion));
});

test("v4 groups both insight readers and their deep links in the same menu section", async t => {
  const vite = await createServer({
    root: fileURLToPath(new URL("../", import.meta.url)), mode: "v4", logLevel: "silent",
    server: { middlewareMode: true, hmr: false, preTransformRequests: false, watch: null },
  });
  t.after(() => vite.close());
  const { currentPage, insightPages, sections, workspaceHref } = await vite.ssrLoadModule("/src/lib/workspaceNavigation.ts");
  const { marketInsightHref } = await vite.ssrLoadModule("/src/lib/marketInsights.ts");
  const group = sections.find(section => section.name === "인사이트");
  assert.deepEqual(group.pages.map(page => page.route), ["/market-insights", "/columns"]);
  assert.equal(workspaceHref(insightPages[0].route), "/v4/market-insights");
  for (const [href, label] of [
    ["/columns?view=archive", "컬럼인사이트"],
    ["/columns/123?tab=body", "컬럼인사이트"],
    ["/market-insights", "인사이트"],
    ["/market-insights/2026-12-03/alphabet", "인사이트"],
  ]) {
    const { section, page } = currentPage(href);
    assert.equal(section, group);
    assert.equal(page.label, label);
  }
  assert.equal(marketInsightHref("memory"), "/v4/market-insights/2026-12-03/memory");
  assert.equal(workspaceHref("/market-insights"), "/v4/market-insights");
  assert.equal(workspaceHref("/columns"), "#/columns");
  // A source link must leave the clean document before the browser creates its
  // history entry. A hash-only navigation here breaks Back in embedded Chrome.
  const originalWindow = globalThis.window;
  try {
    globalThis.window = { location: { pathname: marketInsightHref("memory") } };
    assert.equal(workspaceHref("/columns/224129404995"), "/v4/#/columns/224129404995");
    assert.equal(currentPage("/").page.route, "/market-insights");
  } finally {
    if (originalWindow === undefined) delete globalThis.window;
    else globalThis.window = originalWindow;
  }
});

test("public entry URLs carry hash routes and translate research bookmarks", async t => {
  const server = previewServer();
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => server.close());
  const base = "http://127.0.0.1:" + server.address().port;
  const request = (path, method = "GET") => fetch(base + path, { method, redirect: "manual" });
  for (const path of ["/", "/index.html"]) {
    const res = await request(path + "?view=public#/reports/btc-usd", "HEAD");
    assert.equal(res.status, 307);
    assert.equal(res.headers.get("Location"), "/v4/?view=public");
    assert.equal(res.headers.get("Cache-Control"), "no-store");
  }
  assert.equal((await request("/research/?case=35")).headers.get("Location"), "/v4/#/research/35");
  const shim = "/research/workspace-bookmark.js";
  for (const path of ["/research", "/research/", "/research/index.html", "/research/?embedded=1"]) {
    const res = await request(path);
    assert.equal(res.status, 200);
    assert.ok((await res.text()).includes(shim));
  }
  const script = await (await request(shim)).text();
  for (const [hash, search, expected] of [
    ["#observe", "?market=kr", "/#/observe?market=kr"],
    ["#results", "?from_date=2026-11-20", "/#/results?from_date=2026-11-20"],
    ["", "?case=35&market=us", "/#/research/35?market=us"],
    ["", "?case=other", "/#/research"],
  ]) {
    let destination;
    runInNewContext(script, { URLSearchParams, location: { hash, search, replace: url => destination = url } });
    assert.equal(destination, expected);
  }
  assert.equal((await request("/", "POST")).status, 405);
  assert.equal((await request("/research/lab.js")).status, 404);
});

test("v4 serves independent install assets and switches complete releases", async t => {
  const dir = await mkdtemp(join(tmpdir(), "gant-v4-release-"));
  t.after(async () => {
    assert.equal(dirname(resolve(dir)), resolve(tmpdir()));
    assert.match(basename(dir), /^gant-v4-release-[a-z0-9]+$/i);
    await rm(dir, { recursive: true, force: true });
  });
  const dist = join(dir, "dist");
  const runtime = join(dir, "live");
  await mkdir(join(dist, "assets"), { recursive: true });
  const pwa = new URL("../v4-pwa/", import.meta.url);
  for (const name of ["favicon.svg", "gant.webmanifest", "apple-touch-icon.png", "gant-192.png", "gant-512.png",
    "gant-maskable-192.png", "gant-maskable-512.png"]) {
    await copyFile(fileURLToPath(new URL(name, pwa)), join(dist, name));
  }
  await copyFile(fileURLToPath(new URL("../lab-pwa/gant-sw.js", import.meta.url)), join(dist, "gant-sw.js"));
  const css = "style-aaaaaaaa.css";
  const older = "index-11111111.js";
  const newer = "index-22222222.js";
  const shell = name => '<html><head><title>GANT</title><meta name="description" content="generic"><meta name="forecast-console-access" content="public-readonly">' +
    '<link rel="icon" href="/v4/favicon.svg"><link rel="manifest" href="/v4/gant.webmanifest">' +
    '<link rel="stylesheet" href="/v4/assets/' + css + '"><script src="/v4/assets/' + name + '"></script></head></html>';
  await writeFile(join(dist, "assets", css), "body {}");
  await writeFile(join(dist, "assets", older), "const n = 1;");
  await writeFile(join(dist, "index.html"), shell(older));
  const currentManifest = JSON.parse(await readFile(join(dist, "gant.webmanifest"), "utf8"));
  const legacyIcons = currentManifest.icons.map(icon => ({...icon, src: icon.src.split("?")[0]}));
  await writeFile(join(dist, "gant.webmanifest"), JSON.stringify({...currentManifest, icons: legacyIcons}));
  const sharePath = "/v4/market-insights/2026-12-03/alphabet";
  const shares = [
    {path: "/v4/market-insights", title: "인사이트 · GANT", description: "2026-12-03 · 5편"},
    {path: sharePath, title: "검색 & AI", description: '수익은 "어디서" 왔나'},
  ];
  await writeFile(join(dist, "market-share.json"), JSON.stringify(shares));
  const first = await publish(runtime, dist);
  const server = previewServer(runtime);
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => server.close());
  const base = "http://127.0.0.1:" + server.address().port;
  const request = (path, options) => fetch(base + path, options);
  for (const [host, url] of [["lab.daehun.app", sharePath], ["check.daehun.app", sharePath + "/?kakao_from=chat"]]) {
    const response = await new Promise((resolve, reject) => {
      get(base + url, {headers: {"User-Agent": "KakaoTalk-Scrap/1.0", Host: host}}, resolve).on("error", reject);
    });
    assert.equal(response.statusCode, 200);
    const chunks = [];
    for await (const chunk of response) chunks.push(chunk);
    const html = Buffer.concat(chunks).toString("utf8");
    assert.ok(html.includes('<meta property="og:title" content="검색 &amp; AI">'));
    assert.ok(html.includes('<meta property="og:description" content="수익은 &quot;어디서&quot; 왔나">'));
    assert.ok(html.includes('href="https://lab.daehun.app' + sharePath + '"'));
    assert.ok(html.includes('<meta property="og:url" content="https://lab.daehun.app' + sharePath + '">'));
    assert.ok(html.includes('content="https://lab.daehun.app/v4/gant-512.png"'));
    assert.match(html, /index-11111111/);
  }
  assert.ok((await (await request("/v4/market-insights")).text()).includes('content="https://lab.daehun.app/v4/market-insights"'));
  assert.equal((await request(sharePath, {method: "HEAD"})).status, 200);
  assert.equal((await request("/v4/market-insights/2026-12-03/missing")).status, 404);
  assert.equal((await request("/v4/market-share.json")).status, 404);
  assert.match(await (await request("/v4/")).text(), /index-11111111/);
  assert.equal((await request("/v4", {redirect:"manual"})).headers.get("Location"), "/v4/");
  assert.equal((await request("/api/status")).status, 404);
  assert.equal((await request("/v4/", {method:"POST"})).status, 405);
  assert.equal((await request("/gant-sw.js")).status, 404);
  assert.equal((await request("/v4/gant-sw.js")).headers.get("Service-Worker-Allowed"), "/v4/");
  for (const [root, file, type] of [
    ["/icon.svg", "favicon.svg", "image/svg+xml"],
    ["/favicon.svg", "favicon.svg", "image/svg+xml"],
    ["/favicon.ico", "gant-192.png", "image/png"],
    ["/apple-touch-icon.png", "apple-touch-icon.png", "image/png"],
    ["/apple-touch-icon-precomposed.png", "apple-touch-icon.png", "image/png"],
  ]) {
    const expected = await readFile(new URL(file, pwa));
    const icon = await request(root + "?v=old");
    assert.equal(icon.status, 200);
    assert.equal(icon.headers.get("Content-Type"), type);
    assert.equal(icon.headers.get("Cache-Control"), "no-cache");
    assert.deepEqual(Buffer.from(await icon.arrayBuffer()), expected);
    const head = await request(root, {method:"HEAD"});
    assert.equal(head.status, 200);
    assert.equal(Number(head.headers.get("Content-Length")), expected.length);
    assert.equal(await head.text(), "");
  }
  assert.equal((await request("/favicon.ico", {method:"POST"})).status, 405);
  assert.equal((await request("/other-icon.svg")).status, 404);
  const manifest = await (await request("/v4/gant.webmanifest")).json();
  assert.equal(manifest.id, "/v4/");
  assert.equal(manifest.scope, "/v4/");
  for (const icon of manifest.icons) {
    const response = await request(icon.src);
    const bytes = Buffer.from(await response.arrayBuffer());
    const size = Number(icon.sizes.split("x")[0]);
    assert.equal(bytes.readUInt32BE(16), size);
    assert.equal(bytes.readUInt32BE(20), size);
  }
  await writeFile(join(dist, "index.html"), shell(newer).replace("/v4/favicon.svg", "/v4/favicon.svg?v=obsidian02"));
  await writeFile(join(dist, "gant.webmanifest"), JSON.stringify(currentManifest));
  await assert.rejects(publish(runtime, dist), /Missing assets/);
  assert.match(await (await request("/v4/")).text(), /index-11111111/);
  await writeFile(join(dist, "assets", newer), "const n = 2;");
  shares[1].title = "새로 발행한 제목";
  const updatedIcon = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2 2"><circle cx="1" cy="1" r="1"/></svg>';
  await writeFile(join(dist, "favicon.svg"), updatedIcon);
  await writeFile(join(dist, "market-share.json"), JSON.stringify(shares));
  const second = await publish(runtime, dist);
  assert.notEqual(first, second);
  assert.match(await (await request("/v4/")).text(), /index-22222222/);
  assert.equal(await (await request("/icon.svg")).text(), updatedIcon);
  assert.equal(await (await request("/v4/favicon.svg?v=obsidian02")).text(), updatedIcon);
  for (const icon of currentManifest.icons) {
    const response = await request(icon.src);
    assert.equal(response.status, 200);
    assert.equal(response.headers.get("content-type"), "image/png");
    assert.deepEqual(Buffer.from(await response.arrayBuffer()), await readFile(new URL(icon.src.slice("/v4/".length).split("?")[0], pwa)));
  }
  assert.ok((await (await request(sharePath)).text()).includes('content="https://lab.daehun.app/v4/gant-512.png?v=obsidian02"'));
  assert.match(await (await request(sharePath)).text(), /새로 발행한 제목/);
  assert.equal((await request("/v4/assets/" + older)).status, 200);
  const head = await request("/v4/assets/" + newer, {method:"HEAD"});
  assert.match(head.headers.get("Cache-Control"), /immutable/);
  assert.equal(await head.text(), "");
  await activate(runtime, first);
  assert.equal(await (await request("/icon.svg")).text(), await readFile(new URL("favicon.svg", pwa), "utf8"));
  assert.match(await (await request(sharePath)).text(), /검색 &amp; AI/);
  assert.match(await (await request("/v4/")).text(), /index-11111111/);
});
