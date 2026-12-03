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
  past: string;
  observed: string;
  test: string;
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
      title: "검색 매출은 늘었다. 알파벳은 검색에 덜 의존한다.",
      subtitle: "알파벳의 매출 구성",
      intro: "3분기 검색 매출은 전년보다 12% 늘었고, 전체 매출에서 차지한 비중은 약 49.6%였다. 검색 성장세가 둔해지는 사이 다른 사업을 합친 규모가 검색을 넘어섰다.",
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
      past: "구글은 제미나이를 검색에 적용하고, 내부에서 쓰던 AI 칩인 TPU를 외부에도 판매하겠다는 방침을 밝혔다. 같은 AI 투자가 검색을 개선하는 길과 새 매출원을 만드는 길로 나뉜다.",
      observed: "3분기 검색 매출은 633억 달러였다. GANT 보고서가 재서술한 연결매출 1,275.8억 달러로 나누면 검색 비중은 약 49.6%다. 기사와 보고서가 같은 분기 실적을 다뤘으므로 하나의 관측으로 읽었다.",
      test: "다음 분기에 클라우드 등 다른 부문의 매출과 영업이익이 함께 늘어나는지 본다. 검색 비중만 낮아지고 다른 부문의 이익이 늘지 않으면, AI가 새로운 이익원을 만들었다는 해석은 힘을 잃는다.",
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
      title: "데이터센터의 대출 여력은 임차인의 지갑에서 갈린다.",
      subtitle: "임차인 신용과 차환",
      intro: "입주율이 같아도 임대료를 약속한 고객과 지급보증이 다르면 다음 차환 조건이 달라질 수 있다. 시설을 사들였다는 뉴스에서 먼저 확인할 것은 그 계약을 통해 누구에게 현금이 남는가다.",
      feature: {
        type: "timeline",
        title: "오래된 계약도 다시 쓰인다",
        points: [
          { label: "2023 · 위워크", description: "파산보호 신청 때 임차계약 약 100건의 해지를 제안했다." },
          { label: "2025 · 홈플러스", description: "점포 매각 후에도 임차료 부담이 남아 인하를 요구했다." },
          { label: "2026 · 코어위브", description: "메타 전용 시설과 이용계약을 바탕으로 대출을 추진했다." },
        ],
      },
      past: "위워크와 홈플러스 사례에서는 영업이 흔들리자 임차기간이 남아 있어도 약속한 현금흐름이 재협상 대상이 됐다. 코어위브 사례는 반대 방향을 보여준다. 코어위브는 메타와의 계약을 내세워 자금 조달을 추진했다.",
      observed: "GANT에 보관된 기사 제목은 디지털 리얼티가 디지털 코어 리츠에서 센터 두 곳을 매입했다고 전한다. 확인된 범위는 소유권 이전까지다. 임대 조건과 매입 대가는 알려지지 않았다.",
      test: "인수 후 임대료가 누구에게 들어가며 선순위 대출 상환 뒤 얼마가 남는지 본다. 고객 보증 없이도 차환 금리가 낮아졌다면 임차인 신용이 핵심이라는 해석을 재검토한다.",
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
      title: "고객이 누르는 버튼과 가맹점이 돈 받는 길이 갈라진다.",
      subtitle: "결제 화면과 정산망",
      intro: "화면에서 같은 카드로 결제해도 뒤에서 돈을 보내는 방식은 바뀔 수 있다. 유통사가 고객 접점을 쥐고 정산 사업자가 자금 흐름을 맡는다면 두 회사의 협상력은 서로 다른 곳에서 생긴다.",
      feature: {
        type: "timeline",
        title: "결제 한 건, 두 번의 경쟁",
        points: [
          { label: "고객 접점", description: "월마트 앱과 웹에서 애플페이 옵션이 빠졌다는 기사가 수집됐다." },
          { label: "가맹점 정산", description: "우리금융·쿠팡의 결제·정산 협력 계획이 보도됐다." },
        ],
      },
      past: "소액 결제에서는 건당 중계비가 카드 수입을 넘어설 수 있다. 기존 카드망에 USDC 정산을 붙인 비자 사례는 결제 버튼을 유지한 채 비용 구조를 바꾸는 방법을 보여준다.",
      observed: "한국의 수집 자료는 두 회사의 협력 계획, 미국 자료는 고객 화면 변경까지 전한다. 월마트를 다룬 두 기사 제목은 같은 변경을 가리킨다. 가맹점이 실제로 비용을 절약했는지는 이 자료로 알 수 없다.",
      test: "첫 정산 주기의 입금일과 환전·환불을 포함한 총비용을 고객 결제완료율과 함께 본다. 입금이 빨라져도 비용이나 결제 이탈이 늘면 망을 바꿀 유인은 작아진다.",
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
      title: "새 메모리 시장은 고객 서버가 준비돼야 열린다.",
      subtitle: "CXL의 고객 도입 시점",
      intro: "서버에 외부 메모리를 연결하는 CXL은 칩을 만들 수 있어도 고객의 구매가 늦어질 수 있다. 호환 서버, 고객 인증, 반복 주문이 차례로 이어져야 시험 예산이 구매 예산으로 옮겨간다.",
      feature: {
        type: "timeline",
        title: "두 시점에 공개된 CXL 일정",
        points: [
          { label: "2026년 7월 글", description: "삼성 CXL 3.2의 연말 양산 계획을 소개했다." },
          { label: "2026년 11월 기사 제목", description: "2027년 초 샘플 공급, 하반기 양산 일정을 전했다." },
        ],
      },
      past: "같은 해 HBM4에서도 고객 시험, 인증 마무리, 양산 출하 발표가 따로 나왔다. 출하 발표 뒤에도 고객별 주문 비중은 알려지지 않았다.",
      observed: "7월 글과 11월 제목을 함께 보면 공개 일정의 중심은 2027년으로 옮겨갔다. 모델 번호와 고객, 양산의 기준이 같다는 자료는 없어 두 날짜의 차이를 제품 지연 기간으로 계산할 수 없다.",
      test: "호환 CPU를 쓴 서버 출하와 고객 인증, 뒤이은 반복 주문을 본다. 두 일정이 서로 다른 제품을 가리킨다면 같은 제품의 도입이 늦어졌다는 해석은 거둔다.",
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
      title: "자동차를 실을 배가 있어도 필요한 항로는 빌려야 한다.",
      subtitle: "자체 선대가 비우는 항로",
      intro: "중국 완성차 업체가 배를 늘려도 모든 목적지와 출항일을 자체 선대로 맞추기는 어렵다. 외부 선사의 기회는 수출 총량보다 특정 항로에서 외부 선박을 반복해서 찾는지에 달려 있다.",
      feature: {
        type: "timeline",
        title: "계획에서 실제 선적까지",
        points: [
          { label: "2024년 계획", description: "당시 BYD가 계획한 8척의 연간 운송능력은 약 20만 대였다." },
          { label: "2026년 11월 관측", description: "중국 자동차 업체가 현대글로비스에 선박 이용을 문의했다는 제목이 수집됐다." },
        ],
      },
      past: "2024년 글에 나온 BYD의 2026년 수출 목표는 75만 대였다. 선박의 계획 운송능력과 수출 목표의 차이를 외부 선사의 계약 물량으로 계산할 수 없다. 판매처와 항만이 어디인지에 따라 실제 수요가 달라진다.",
      observed: "11월 보관 자료로는 외부 선박 이용 문의까지 확인된다. 문의한 곳이 BYD인지, 계약이 체결됐는지, 몇 대를 보냈는지는 드러나지 않았다.",
      test: "항차별 선적에서 고객·항로·최소보장 물량을 확인한다. 새 자체 선박을 투입한 뒤 같은 항로에서 문의가 끊긴다면 외부 선사의 기회는 일시적이었다고 판단한다.",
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
