import { columnHref } from "./columns";
import { marketIndexPath, marketTopicPath } from "./marketInsightPaths";

type InsightSource = {
  label: string;
  title: string;
  href: string;
  external?: boolean;
  excerpt?: { basis: string; text: string };
};
type InsightFeature =
  | { type: "bars"; title: string; unit: string; caption: string; scaleMax: number; points: { label: string; value: number }[] }
  | { type: "timeline"; title: string; points: { label: string; description: string }[] };

type MarketInsight = {
  slug: string;
  sector: string;
  title: string;
  subtitle: string;
  intro: string;
  feature: InsightFeature;
  sections: { heading: string; body: string }[];
  sourceNote?: string;
  sources: InsightSource[];
};

function column(id: string, date: string, title: string): InsightSource {
  return { label: date + " · 컬럼", title, href: columnHref(undefined, id) };
}

function news(id: string, title: string, href: string): InsightSource {
  return { label: id + " · 보관 기사 제목", title, href, external: true };
}

// Published, edited copy only. The research archive and model working files stay outside the public bundle.
export const marketInsightEdition: { date: string; topics: MarketInsight[] } = {
  date: "2026-12-03",
  topics: [
    {
      slug: "alphabet",
      sector: "검색·AI",
      title: "알파벳, 3분기엔 검색을 제외한 매출이 더 컸다",
      subtitle: "알파벳의 매출 구성",
      intro: "3분기 구글 검색 매출은 633억 달러로 지난해 같은 기간보다 12% 늘었어요. 알파벳 전체 매출은 24.7% 늘었고, 검색이 차지한 비중은 49.6%였어요.",
      feature: {
        type: "bars",
        title: "알파벳 검색 매출 증가율",
        unit: "전년 동기 대비",
        caption: "2026년 1–3분기 · 10월 29일 실적 해설 기준",
        scaleMax: 20,
        points: [
          { label: "1분기", value: 19 },
          { label: "2분기", value: 17 },
          { label: "3분기", value: 12 },
        ],
      },
      sections: [
        {
          heading: "검색에 적용한 AI, 외부 판매를 추진하는 AI 칩",
          body: "구글은 제미나이를 검색에 적용했어요. 자체 데이터센터에서 쓰던 AI 칩은 다른 회사에도 판매하겠다고 밝혔어요. 검색 개선은 기존 광고 사업에 도움이 될 수 있고, 칩을 외부에 팔면 별도 매출이 생겨요. 다만 이번에 확인한 자료로는 칩 판매가 검색 매출 비중에 얼마나 영향을 줬는지 알 수 없어요.",
        },
        {
          heading: "클라우드 매출과 영업이익",
          body: "검색을 제외한 사업의 매출이 커져도 AI 투자가 얼마나 이익을 냈는지는 별개의 문제예요. 다음 분기에는 클라우드 매출이 늘 때 영업이익도 함께 늘어나는지 살펴볼 필요가 있어요.",
        },
      ],
      sourceNote: "검색 매출 633억 달러를 알파벳 연결매출 1,275.8억 달러로 나눈 비중이에요. 연결매출과 증가율 24.7%는 발행 당시 GANT 리포트에 적힌 수치예요. 기사와 리포트가 같은 분기 실적을 다뤄 한 건의 근거로 봤어요.",
      sources: [
        column("224088297516", "2025-11-26", "AI 거품이 아니라 Open AI 거품인가? (feat 구글 TPU vs 엔비디아)"),
        column("224129404995", "2026-01-01", "반도체 전쟁 근황 A/S (feat 삼성전자, HBM, TPU)"),
        column("224457360826", "2026-10-29", "구글 실적쇼크 뜯어보기"),
        news("US-N0562", "Google Search is now less than half of Alphabet’s revenue",
          "https://www.kadoa.com/companies/insights/google-search-below-half"),
        {
          label: "리포트 1398 · GANT 모델 재서술",
          title: "알파벳 분석 리포트",
          href: "#/reports/googl?report=1398",
          excerpt: {
            basis: "펀더멘털 분석 4행 · 모델이 재서술한 분기 실적",
            text: "3분기 매출은 1,275.8억 달러(+24.7%), 영업이익은 405.8억 달러(+29.9%)로 전년 동기 대비 크게 늘었다.",
          },
        },
      ],
    },
    {
      slug: "datacenter",
      sector: "데이터센터 금융",
      title: "데이터센터 대출, 임차인 신용이 변수",
      subtitle: "임차인 신용과 차환",
      intro: "데이터센터가 만실이어도 입주사가 임대료를 제때 내지 못하면 건물주의 대출 상환에 차질이 생겨요. 만기가 돌아왔을 때 어떤 금리로 다시 빌릴지는 입주사의 신용과 임대료 보증 조건에 따라 달라질 수 있어요.",
      feature: {
        type: "timeline",
        title: "임차계약 재협상과 자금 조달 사례",
        points: [
          { label: "2023 · 위워크", description: "파산보호를 신청하면서 임차계약 약 100건을 해지하자고 제안했어요." },
          { label: "2025 · 홈플러스", description: "매각한 점포를 빌려 쓰던 중 임차료 인하를 요구했어요." },
          { label: "2026 · 코어위브", description: "메타 전용 시설과 메타와의 이용계약을 근거로 대출을 추진했어요." },
        ],
      },
      sections: [
        {
          heading: "장기계약에 담긴 신용 위험",
          body: "위워크는 계약 해지를, 홈플러스는 임차료 인하를 요구했어요. 두 경우 모두 계약 기간이 남아 있어도 건물주가 받을 임대료는 줄어들 수 있었죠. 코어위브는 메타에서 받을 시설 이용료를 근거로 자금을 조달하려 했어요. 이 경우에는 계약 기간과 함께 메타가 이용료를 낼 능력도 중요해요.",
        },
        {
          heading: "디지털 리얼티가 인수한 센터 두 곳",
          body: "디지털 리얼티가 디지털 코어 리츠에서 데이터센터 두 곳을 인수했다는 보도가 나왔어요. 보관된 기사 제목에는 매입 가격과 임대 조건이 나오지 않아요. 임대료 수입에서 선순위 대출을 갚고 얼마가 남는지는 계산하기 어려워요. 다음 차환 때 고객의 지급보증 없이도 금리가 낮아진다면 임차인 신용이 대출 조건에 미친 영향은 다시 따져봐야 해요.",
        },
      ],
      sources: [
        column("223258684768", "2023-11-09", "파월 vs 옐런 (feat 미국국채 금리, 위워크 파산, 상업용부동산)"),
        column("224062058114", "2025-11-03", "홈플러스와 데이터센터가 묘하게 비슷한데 괜찮을까?"),
        column("224494029740", "2026-11-27", "코어위브는 어떻게 45억달러 대출을 받을 수 있을까?"),
        news("US-N0342", "News | Digital Realty buys two data centers from Digital Core REIT as seller looks to invest in Asia",
          "https://news.google.com/rss/articles/CBMiugFBVV95cUxPcXpMaHlqVVFUS0ZVR0Z1VDJYNDVzQWhLb0E2UGl5cVZrdEZ1REwydjRITzhXbWNpd2JSWUR5c0gxRW54SzB0ejFsNWxQV0NTWnBrRmxxYmduWHNBMnYxdlJMOWg5UEI5MXdFRHhaNzhYcWx2OHFabEFkTnR6QjR5NkdYY2NFMk1Vem9JRkQ5a1NMZjdRYklxenBxUlVrVUNfa2YzRklPXzllb1RNRDRjb0RCMFlDd1pBNEE"),
      ],
    },
    {
      slug: "payments",
      sector: "유통·결제",
      title: "월마트는 온라인 결제에서 애플페이 제외, 우리금융·쿠팡은 정산 협력 추진",
      subtitle: "결제 화면과 정산망",
      intro: "손님이 결제를 마쳐도 판매자에게 곧바로 대금이 들어오지는 않아요. 월마트 관련 보도는 손님이 쓸 수 있는 결제 수단을 다뤘고, 우리금융과 쿠팡의 협력 계획은 판매자가 대금을 받는 과정까지 포함해요.",
      feature: {
        type: "timeline",
        title: "결제 수단과 가맹점 정산",
        points: [
          { label: "고객 접점", description: "월마트 앱과 웹사이트에서 애플페이가 빠졌다는 보도가 나왔어요." },
          { label: "가맹점 정산", description: "우리금융과 쿠팡이 결제와 정산 분야에서 협력할 계획이라고 보도됐어요." },
        ],
      },
      sections: [
        {
          heading: "같은 결제 수단으로도 정산 방식은 달라져요",
          body: "비자는 기존 카드망에 USDC로 대금을 정산하는 방식을 도입했어요. 손님이 전처럼 카드로 결제해도 금융사 사이에 대금을 주고받는 방식은 달라질 수 있어요. 월마트의 애플페이 제외를 다룬 기사 두 건은 같은 소식이에요. 이 보도에서 확인되는 변화는 고객 화면의 결제 수단까지예요.",
        },
        {
          heading: "판매자가 실제로 받는 금액",
          body: "우리금융과 쿠팡의 협력 내용을 평가하려면 실제 서비스를 시작한 뒤 판매자의 입금일과 총수수료를 비교해야 해요. 정산이 빨라져도 환전·환불 비용이 늘면 판매자에게 남는 금액은 줄 수 있어요. 결제 수단이 바뀐 뒤 주문을 끝까지 마친 고객의 비율도 함께 봐야 해요. 지금 나온 보도에는 이런 결과가 담겨 있지 않아요.",
        },
      ],
      sources: [
        column("223694304442", "2024-12-16", "연말 금융권 근황(feat 여신전문사, 카드사, 리볼빙)"),
        column("223835128637", "2025-04-16", "트럼프가 스테이블코인을 미는 이유"),
        column("224159321196", "2026-01-26", "비자 vs 마스터, 카드 전쟁이 시작되었다 (feat 스테이블 코인)"),
        news("KR-N0152", "[스테이블코인 승부수①] 우리금융, 쿠팡과 손잡고 결제ㆍ정산시장 공략",
          "https://news.google.com/rss/articles/CBMiZEFVX3lxTE1UQzR2ald3Z2lKMFYtNjA2S2M3ZXpfZ3hsOEhOYU5LM0pTd1dGWlRzTkJ1UVNQczRvQnV5M2Q5WVpPRDNXckxBT3JCenFjNEJxRi1TblZSVGFtTGprR2NZMEUxV1I"),
        news("US-N0062", "Apple Pay vanishes from Walmart app & website without explanation",
          "https://news.google.com/rss/articles/CBMiqgFBVV95cUxNQ2YwV2J3ZzRGMTMtR0VCYU5jcWZ4S1ExMWVELWItb2pmcE1CNVdDcllVZEZ2OUpxRkVQaUUtNDdhM2NMZDRRc1p0anVTR3g0X3N6M1EtSENFQThDXzZrQUF0bW1MNkVYU3dsQ0NoQ2tqbUZ4ZzROeng3dkF5OXJqQmM1aTZ3aE96YURMRDZ3SGk3RFZpXzBOcGNhLS1pQldla2ZFNXVnZWJKQQ"),
        news("US-N0082", "Walmart drops Apple Pay support from its app and website",
          "https://news.google.com/rss/articles/CBMikgFBVV95cUxOYWVWZjU3VHkyQUpJclZuUThNMUxTTDRTbHNGUS1FMnJENjVuSkNiOVFYaUZIX1dtZ2F3eW5zMkxITDJWLWsxbEI4T3FyU09mQWMtR1FKb2xJelBTZzJ5bDBsTnlKc2EwOWhrbndIX3BDN2djT29PdnBOQUk5bFNLYTZRTmdqMFdyUmN0LXR5MGNBQQ"),
      ],
    },
    {
      slug: "memory",
      sector: "서버 메모리",
      title: "삼성 CXL 메모리, 양산 일정만으론 수요 판단 일러",
      subtitle: "CXL의 고객 도입 시점",
      intro: "CXL은 서버에 외부 메모리를 연결해 쓸 수 있게 하는 규격이에요. 삼성전자가 메모리를 양산해도 고객사가 호환되는 서버에서 성능을 확인하고 주문해야 실제 매출로 이어져요.",
      feature: {
        type: "timeline",
        title: "삼성 CXL 3.2 공급 일정",
        points: [
          { label: "2026년 7월 글", description: "삼성전자가 연말 양산을 계획하고 있다고 소개했어요." },
          { label: "2026년 11월 기사 제목", description: "2027년 초 샘플 공급, 하반기 양산 계획을 전했어요." },
        ],
      },
      sections: [
        {
          heading: "7월 계획과 11월 보도의 차이",
          body: "7월 글은 삼성 CXL 3.2의 양산 시점을 2026년 말로, 11월 기사 제목은 2027년 하반기로 잡았어요. 두 자료가 같은 제품과 고객사를 가리키는지, 양산의 기준이 같은지는 확인하기 어려워요. 날짜 차이만으로 실제 양산이 늦어졌다고 단정할 수는 없어요.",
        },
        {
          heading: "고객 인증과 반복 주문",
          body: "HBM4 때는 고객사 시험과 인증, 양산 출하가 서로 다른 시점에 보도됐어요. CXL도 호환 서버가 출하된 뒤 어느 고객사가 인증을 마치고 발주하는지 봐야 해요. 첫 발주 뒤 같은 고객의 추가 주문이 확인되면 시험용 물량을 넘어선 수요로 볼 근거가 생겨요.",
        },
      ],
      sources: [
        column("224129404995", "2026-01-01", "반도체 전쟁 근황 A/S (feat 삼성전자, HBM, TPU)"),
        column("224178245022", "2026-02-10", "삼성전자, HBM4 엔비디아 납품 근황(feat 99치킨)"),
        column("224181612720", "2026-02-13", "삼성전자, HBM4 엔비디아 납품 근황 A/S"),
        column("224351546006", "2026-07-21", "삼성전자와 SK하이닉스가준비하는 CXL이 뭘까?"),
        news("KR-N0032", "삼성전자, 내년 초 CXL 3.2 샘플 공급...하반기 양산",
          "https://news.google.com/rss/articles/CBMiZkFVX3lxTFA0cFdHZFZxVGZISzdzWnpRSDF1RWFLNnRKZkFld0lWSFFsM3ctV2JQR1Rya3BtVVdObUU4NHlQa0ZKeTNObWtILWNpQV9iQ0lJLTVPTWx1VWMyN2dac2lhb1RaWVFwUQ"),
      ],
    },
    {
      slug: "shipping",
      sector: "자동차 해운",
      title: "중국차 운송, 외부 선사 일감은 항로와 출항일에 달렸다",
      subtitle: "항로별 외부 선박 수요",
      intro: "중국 완성차 업체가 운반선을 늘려도 수출 일정과 자체 선박의 운항 일정이 늘 맞지는 않아요. 현대글로비스의 일감은 중국차 수출 규모뿐 아니라 어느 항로에서 얼마나 자주 외부 선박을 찾느냐에 달려 있어요.",
      feature: {
        type: "timeline",
        title: "자체 선박 계획과 외부 선사 이용 문의",
        points: [
          { label: "2024년 계획", description: "BYD가 계획한 운반선 8척의 연간 운송 능력은 약 20만 대였어요." },
          { label: "2026년 11월 관측", description: "중국 자동차 업체가 현대글로비스에 선박 이용을 문의했다는 보도가 나왔어요." },
        ],
      },
      sections: [
        {
          heading: "수출 목표와 선박 운송 능력",
          body: "2024년 글에 따르면 BYD가 세운 2026년 수출 목표는 75만 대였어요. 당시 계획한 배 여덟 척으로 1년에 약 20만 대를 실을 수 있으니 차이는 55만 대예요. 이 차이를 외부 선사의 수주 물량으로 계산할 수는 없어요. 실제 수출 대수와 목적지, 출항일에 따라 필요한 배가 달라지기 때문이에요.",
        },
        {
          heading: "문의 이후 확인할 계약과 선적",
          body: "11월 기사 제목에서 확인할 수 있는 건 중국 자동차 업체가 현대글로비스에 배를 빌릴 수 있는지 물었다는 사실까지예요. 그 업체가 BYD였는지, 계약을 맺고 실제로 차를 실었는지는 나오지 않아요. 자체 운반선을 추가로 투입한 뒤에도 같은 항로에서 외부 선사에 운송을 맡기는지 봐야 일감이 얼마나 지속될지 판단할 수 있어요.",
        },
      ],
      sources: [
        column("223596853003", "2024-09-26", "주절주절.. 현대글로비스 BYD 전기차 운송(feat 자동차운반선)"),
        column("223973011829", "2025-08-17", "중국 전기차가 한국에 들어오기 시작했다. (feat BYD)"),
        column("224314709934", "2026-06-14", "컨테이너가 바꾼 역사와 부산항 이야기"),
        news("KR-N0132", "중국차 \"배 좀 빌려달라\" 호소…현대글로비스, 운송 호황",
          "https://news.google.com/rss/articles/CBMiWkFVX3lxTE9BOVhYWjBMTEJNSWcyTW5UQkRDaTJncEdHMS1iZjJLZVVIeDFtUkZ1dzBjZjd4YkdPODd3NUJqZ0I0dnpRcW0tWVFSZWJLajM2RjJ0T3JsSEVsdw"),
      ],
    },
  ],
};

export function marketInsightHref(topic?: string) {
  return topic ? marketTopicPath(marketInsightEdition.date, topic) : marketIndexPath;
}
