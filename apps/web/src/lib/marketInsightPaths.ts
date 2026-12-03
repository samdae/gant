export const marketIndexPath = "/v4/market-insights";

export function marketTopicPath(date: string, slug: string) {
  return marketIndexPath + "/" + encodeURIComponent(date) + "/" + encodeURIComponent(slug);
}

export function marketPathParams(path: string): { edition?: string; topic?: string } | null {
  const match = /^\/v4\/market-insights(?:\/(\d{4}-\d{2}-\d{2})\/([a-z0-9-]+))?\/?$/.exec(path);
  return match ? { edition: match[1], topic: match[2] } : null;
}
