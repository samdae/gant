import catalog from "../../../../packages/tradingagents/forecast_lab/web/instrument-names.json";

const initialLetters = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ";
const names: Record<string, string> = catalog;
const alphabetNames = ["구글", "알파벳", "Google", "Alphabet"];
const aliases: Record<string, string[]> = { GOOG: alphabetNames, GOOGL: alphabetNames };

function compact(value: string) {
  return value.normalize("NFKC").toLowerCase().replace(/\s+/gu, "")
    .replace(/[ᄀ-ᄒ]/gu, (letter) => initialLetters[letter.charCodeAt(0) - 0x1100]);
}

/** Build once per input change. Literal syllables and initials may also be mixed (e.g. 구ㄱ). */
export function tickerMatcher(query: string) {
  const needle = compact(query);
  const combined = /\S\s+\S/u.test(query.trim());
  const initialSearch = [...needle].some((letter) => initialLetters.includes(letter));
  const pattern = new RegExp([...needle].map((letter) => {
    const index = initialLetters.indexOf(letter);
    if (index < 0) return letter.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const first = 0xac00 + index * 588; // 21 vowels × 28 final consonants per initial
    return `[${letter}${String.fromCharCode(first)}-${String.fromCharCode(first + 587)}]`;
  }).join(""), "u");

  return (ticker: string, ...labels: (string | null | undefined)[]) => {
    if (!needle) return true;
    const symbol = ticker.trim().toUpperCase();
    if (pattern.test(compact(symbol))) return true;
    return [names[symbol], ...labels, ...(aliases[symbol] ?? [])].some((label) => {
      if (!label) return false;
      // A single initial should find a company, rather than its parenthesized sector.
      const value = (initialSearch ? label.split(/[（(]/u, 1)[0] : label).trim();
      const labelText = compact(value);
      if (pattern.test(labelText) || (combined && pattern.test(compact(symbol) + labelText))) return true;
      if (/^sk(?=$|[\s가-힣0-9(])/iu.test(value)) return pattern.test(compact("에스케이" + value.slice(2)));
      if (value.startsWith("에스케이")) return pattern.test(compact("SK" + value.slice(4)));
      return false;
    });
  };
}
