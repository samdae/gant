import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "vite";

test("ticker queries match Korean initials, issuer names and traded symbols", async () => {
  const vite = await createServer({ configFile: false, server: { middlewareMode: true }, logLevel: "silent" });
  try {
    const { tickerMatcher: match } = await vite.ssrLoadModule("/src/lib/tickerSearch.ts");
    for (const q of ["ㄱ", "ᄀᄀ", "구ㄱ", "구글", "알파벳", "Google", "alphabet", "GoOg"]) {
      assert.ok(match(q)("GOOGL", "Alphabet Inc."), q);
      assert.ok(match(q)("GOOG", "Alphabet Class C"), q);
    }
    for (const q of ["에스케", "에스케이", "에스케이 하이닉스", "sk 하이", "SKㅎㅇ", "000660.ks"]) {
      assert.ok(match(q)("000660.KS", "SK hynix"), q);
    }
    assert.ok(match("에스케이")("096770.KS"));
    assert.ok(match("SK바이오")("302440.KS", "에스케이바이오사이언스"));
    assert.ok(match("ㅅㅅㅈ")("005930.KS", "삼성전자"));
    assert.ok(match("전기차")("TSLA"));
    assert.ok(match("GOOGL 구글")("GOOGL"));
    assert.ok(match("brk.b")("BRK.B", "Berkshire"));
    assert.ok(match("")("KO"));
    assert.equal(match("ㄱ")("TSLA"), false, "single initials should not pull in a sector annotation");
    assert.equal(match("에스케이")("SKY", "Skyline"), false);
    assert.equal(match(".*")("GOOGL"), false);
    assert.equal(match("ㅅㅅㅈ")("UNKNOWN", "삼성증권"), true);
    assert.equal(match("ㅅㅅㅈ")("UNKNOWN", "삼화전자"), false);
  } finally {
    await vite.close();
  }
});
