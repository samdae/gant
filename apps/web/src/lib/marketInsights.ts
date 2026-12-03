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
      title: "알파벳 매출의 나머지 절반",
      subtitle: "알파벳의 매출 구성",
      intro: "구글의 올 3분기 검색 매출은 작년 같은 기간보다 12% 늘었다. 그런데 알파벳 매출 100달러 가운데 검색 몫은 49달러 60센트였다. 같은 기간 회사 전체 매출이 25% 가까이 늘었기 때문이다.",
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
          heading: "구글이 만들던 칩을 밖에 판다면",
          body: "구글은 제미나이를 검색에 붙였다. 한편으론 자기 데이터센터에서 쓰던 AI 칩을 다른 회사에도 팔겠다고 했다. 칩 덕에 검색이 좋아지면 광고 사업에 보탬이 된다. 그 칩을 다른 회사가 사 가면 구글에는 새 고객이 생긴다. 이번 실적만으로 칩 판매가 검색 비중을 얼마나 낮췄는지는 알 수 없다.",
        },
        {
          heading: "다음 실적표에서 볼 곳",
          body: "검색 밖 매출은 벌써 절반을 넘었다. 이제 궁금한 건 그 절반에서 얼마를 남기느냐다. 다음 분기에 클라우드 매출이 늘 때 영업이익도 따라오는지 보자. 매출만 커진다면 AI가 알파벳의 새 이익원으로 자리 잡았다는 판단은 이르다.",
        },
      ],
      sourceNote: "숫자 근거는 검색 매출 633억 달러, 알파벳 연결매출 1,275.8억 달러입니다. 전체 매출 증가율 24.7%는 발행 당시 GANT 리포트가 재서술한 수치이며, 같은 분기 실적을 다룬 기사는 독립적인 추가 근거로 세지 않았습니다.",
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
      title: "데이터센터 대출, 임대료는 누가 보증하나",
      subtitle: "임차인 신용과 차환",
      intro: "서버가 빈틈없이 들어찬 데이터센터라도 은행이 궁금해할 일이 하나 있다. 입주사가 어려워지면 남은 계약 기간의 임대료는 누가 낼까. 그 답에 따라 만기 때 다시 돈을 빌리는 조건도 달라질 수 있다.",
      feature: {
        type: "timeline",
        title: "오래된 계약도 다시 쓰인다",
        points: [
          { label: "2023 · 위워크", description: "파산보호 신청 때 임차계약 약 100건의 해지를 제안했다." },
          { label: "2025 · 홈플러스", description: "점포 매각 후에도 임차료 부담이 남아 인하를 요구했다." },
          { label: "2026 · 코어위브", description: "메타 전용 시설과 이용계약을 바탕으로 대출을 추진했다." },
        ],
      },
      sections: [
        {
          heading: "긴 계약도 고쳐 쓴다",
          body: "위워크는 파산보호를 신청하면서 임차계약 약 100건을 해지하자고 했다. 홈플러스는 팔았던 점포를 빌려 쓰다가 임차료를 낮춰 달라고 했다. 코어위브는 거꾸로 메타와 맺은 계약을 앞세워 대출을 추진했다. 세 사례를 함께 보면 은행이 계약 기간만큼이나 돈을 낼 상대를 따지는 이유가 보인다.",
        },
        {
          heading: "센터 두 곳을 사들였다는 뉴스",
          body: "디지털 리얼티가 센터 두 곳을 샀다는 보도가 있었다. 기사 제목에는 매입가도 임대 조건도 없다. 임대료에서 선순위 대출을 갚고 얼마가 남을지, 인수 자체가 좋은 거래였을지는 아직 계산하기 어렵다. 고객 보증 없이도 더 낮은 금리로 갈아탔다면 임차인의 신용을 얼마나 중요하게 봐야 할지도 다시 따져볼 만하다.",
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
      title: "손님이 결제를 마친 뒤에도 돈은 움직인다",
      subtitle: "결제 화면과 정산망",
      intro: "손님에게 결제는 화면에 ‘완료’가 뜨면 끝난다. 가게 입장에선 통장에 돈이 들어와야 끝난다. 두 순간 사이에 며칠이 걸리고 수수료로 얼마를 떼느냐에 따라, 같은 결제 버튼도 가게에는 전혀 다른 거래가 된다.",
      feature: {
        type: "timeline",
        title: "결제 한 건, 두 번의 경쟁",
        points: [
          { label: "고객 접점", description: "월마트 앱과 웹에서 애플페이 옵션이 빠졌다는 기사가 수집됐다." },
          { label: "가맹점 정산", description: "우리금융·쿠팡의 결제·정산 협력 계획이 보도됐다." },
        ],
      },
      sections: [
        {
          heading: "월마트와 쿠팡에서 벌어진 서로 다른 일",
          body: "월마트 앱과 웹에서 애플페이 버튼이 사라졌다는 보도가 나왔다. 우리금융과 쿠팡은 결제와 정산을 함께 하겠다는 계획을 내놨다. 월마트 사례에서 보이는 건 손님이 쓸 수 있는 결제 수단이다. 쿠팡 쪽에서 궁금한 건 앞으로 판매자가 돈을 받는 방식이다.",
        },
        {
          heading: "가게 통장에 남는 금액",
          body: "비자는 기존 카드망에 USDC 정산을 붙였다. 손님이 쓰는 카드를 그대로 둬도 뒤쪽에서 돈을 보내는 방법은 바꿀 수 있다는 사례다. 새 정산 방식의 가치는 판매자가 며칠 일찍 얼마를 받는지에서 드러난다. 환전·환불 비용까지 빼면 지금보다 더 남을까. 그동안 결제를 포기하는 손님은 늘지 않을까. 이번에 나온 두 소식만으로는 거기까진 알 수 없다.",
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
      title: "삼성이 메모리를 만들면, 누가 꽂아 쓸까",
      subtitle: "CXL의 고객 도입 시점",
      intro: "CXL은 서버에 메모리를 더 연결할 수 있게 해주는 기술이다. 삼성이 칩을 내놓아도 고객이 쓰는 서버에 맞아야 주문이 들어온다. 그래서 양산 날짜만 보고는 이 시장이 언제 열릴지 짚기 어렵다.",
      feature: {
        type: "timeline",
        title: "두 시점에 공개된 CXL 일정",
        points: [
          { label: "2026년 7월 글", description: "삼성 CXL 3.2의 연말 양산 계획을 소개했다." },
          { label: "2026년 11월 기사 제목", description: "2027년 초 샘플 공급, 하반기 양산 일정을 전했다." },
        ],
      },
      sections: [
        {
          heading: "7월의 연말과 11월의 내년",
          body: "7월 글에는 삼성 CXL 3.2의 연말 양산 계획이 나왔다. 11월 기사 제목에는 2027년 초 샘플 공급, 하반기 양산이라고 적혔다. 달력만 보면 일정이 밀린 듯하다. 다만 두 자료가 같은 모델과 고객을 두고 말했는지, 어디부터 양산이라고 쳤는지는 확인되지 않았다.",
        },
        {
          heading: "샘플 다음에 들어오는 주문",
          body: "HBM4 때도 고객 시험과 인증, 양산 출하 소식은 따로 나왔다. CXL에선 호환 서버가 실제로 출하되고 고객 인증을 마친 뒤, 같은 고객이 다시 주문하는 순간이 더 궁금하다. 시험 삼아 써 본 부품을 계속 살지 말지가 그때 드러나기 때문이다.",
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
      title: "중국차 업체가 배를 늘리면 현대글로비스의 일감은 줄까",
      subtitle: "자체 선대가 비우는 항로",
      intro: "자동차 회사가 배를 사도 그 배가 매번 필요한 항구에 있는 건 아니다. 유럽으로 차를 보내야 하는 날 자체 선박이 다른 항로를 돌고 있다면 외부 선사에 빈자리를 묻게 된다. 현대글로비스의 기회도 그런 항로가 어디에, 얼마나 자주 생기느냐에 달려 있다.",
      feature: {
        type: "timeline",
        title: "계획에서 실제 선적까지",
        points: [
          { label: "2024년 계획", description: "당시 BYD가 계획한 8척의 연간 운송능력은 약 20만 대였다." },
          { label: "2026년 11월 관측", description: "중국 자동차 업체가 현대글로비스에 선박 이용을 문의했다는 제목이 수집됐다." },
        ],
      },
      sections: [
        {
          heading: "배가 여덟 척이어도",
          body: "2024년 글에서 BYD가 계획한 배 여덟 척의 연간 운송능력은 약 20만 대였다. 당시 내건 2026년 수출 목표는 75만 대. 두 수를 빼면 55만 대지만, 그 숫자가 곧바로 외부 선사의 일감이 되진 않는다. 어느 항구에 언제 차를 보내야 하는지가 빠져 있다.",
        },
        {
          heading: "한 번의 문의가 반복될까",
          body: "11월에는 중국 자동차 업체가 현대글로비스에 배를 빌릴 수 있는지 물었다는 보도가 나왔다. 문의한 곳이 BYD였는지, 실제로 차를 실었는지는 기사 제목에 나오지 않는다. 자체 선박을 더 투입한 뒤에도 같은 항로에서 외부 배를 계속 쓴다면, 그때는 현대글로비스가 꾸준히 맡을 물량을 이야기할 수 있다.",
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
