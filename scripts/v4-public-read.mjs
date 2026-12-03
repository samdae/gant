// All v4 projections read from the existing public, read-only gateway.
export async function readPublic(path, signal) {
  const response = await fetch("http://127.0.0.1:8025" + path, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(4000)]),
    redirect: "error", headers: { Accept: "application/json" },
  });
  if (!response.ok || !response.headers.get("content-type")?.includes("application/json")) {
    await response.body?.cancel();
    throw Error("Public reader is unavailable");
  }
  const chunks = [];
  let size = 0;
  for await (const chunk of response.body) {
    size += chunk.length;
    if (size > 8 * 1024 * 1024) throw Error("Oversized public read");
    chunks.push(chunk);
  }
  return JSON.parse(Buffer.concat(chunks).toString("utf8"));
}
