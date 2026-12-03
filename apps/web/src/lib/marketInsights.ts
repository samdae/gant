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
      title: "알파벳은 이제 검색 밖에서 더 많은 매출을 올려요",
      subtitle: "알파벳의 매출 구성",
      intro: "구글의 3분기 검색 매출은 작년 같은 기간보다 12% 늘었어요. 그런데 알파벳 매출 100달러 가운데 검색에서 나온 돈은 약 49달러 60센트였어요. 검색도 성장했지만, 같은 기간 알파벳 전체 매출은 25% 가까이 늘었거든요.",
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
          heading: "구글이 쓰던 AI 칩을 다른 회사도 산다면",
          body: "구글은 제미나이를 검색에 적용했어요. 또 구글 데이터센터에서 쓰던 AI 칩을 다른 회사에도 팔겠다고 했죠. 그 칩으로 검색이 좋아지면 광고 사업에 도움이 되고, 다른 회사가 칩을 사 가면 구글에 새 매출이 생겨요. 이번 실적만으로는 칩 판매가 검색의 매출 비중을 바꿨는지까지 알 수 없어요.",
        },
        {
          heading: "다음 실적표에서 볼 숫자",
          body: "검색 밖에서 올린 매출이 절반을 넘었다면, 거기서 얼마를 남겼는지도 궁금해져요. 다음 분기에 클라우드 매출이 늘면 영업이익도 함께 늘었는지 볼 만해요. 매출만 늘었다면 AI가 알파벳의 새 이익원으로 자리 잡았다고 말하기엔 일러요.",
        },
      ],
      sourceNote: "검색 매출 633억 달러를 알파벳 연결매출 1,275.8억 달러로 나누면 약 49.6%예요. 연결매출과 그 증가율 24.7%는 발행 당시 GANT 리포트가 옮겨 적은 수치예요. 같은 분기 실적을 소개한 기사도 있어서, 근거를 셀 때는 같은 실적을 한 번만 반영했어요.",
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
      title: "데이터센터 대출에서 임대료 보증이 왜 중요할까요?",
      subtitle: "임차인 신용과 차환",
      intro: "서버가 가득 찬 데이터센터도 입주사가 어려워지면 임대료가 밀릴 수 있어요. 그때 남은 계약 기간의 임대료를 누가 내줄까요? 그 약속에 따라 건물주가 대출 만기에 다시 돈을 빌릴 때의 조건도 달라질 수 있어요.",
      feature: {
        type: "timeline",
        title: "임대료와 이용료를 둘러싼 세 가지 계약",
        points: [
          { label: "2023 · 위워크", description: "파산보호를 신청하면서 임차계약 약 100건을 해지하자고 했어요." },
          { label: "2025 · 홈플러스", description: "점포를 판 뒤에도 임차료 부담이 남자 임차료를 낮춰 달라고 했어요." },
          { label: "2026 · 코어위브", description: "메타 전용 시설과 메타가 맺은 이용계약을 바탕으로 대출을 추진했어요." },
        ],
      },
      sections: [
        {
          heading: "긴 계약도 다시 협상할 수 있어요",
          body: "위워크가 파산보호를 신청할 때나 홈플러스가 임차료 인하를 요구할 때나 계약 기간은 아직 남아 있었어요. 그래도 임대료를 받을 쪽에선 약속한 돈이 제때 들어올지 다시 따져야 했죠. 코어위브는 반대의 경우예요. 메타와 맺은 계약을 은행에 내세워 돈을 빌리려고 했어요.",
        },
        {
          heading: "센터 두 곳을 샀다는 소식에서 더 궁금한 점",
          body: "디지털 리얼티가 데이터센터 두 곳을 샀다는 보도가 있었어요. 기사 제목에는 매입 가격도, 어떤 조건으로 임대했는지도 나오지 않아요. 임대료를 받아 먼저 갚아야 할 대출부터 갚으면 얼마가 남을지 아직 계산하기 어려워요. 나중에 고객의 지급보증 없이도 더 낮은 금리로 대출을 갈아탔다면, 임차인의 신용이 차환 조건을 얼마나 좌우했는지 다시 살펴봐야 해요.",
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
      title: "손님이 결제를 마쳐도 가게는 돈을 기다려요",
      subtitle: "결제 화면과 정산망",
      intro: "손님은 화면에 ‘결제 완료’가 뜨면 주문을 마쳐요. 가게는 그때부터 통장에 돈이 들어오길 기다리죠. 같은 버튼으로 받은 결제라도 입금까지 며칠이 걸리고 수수료를 얼마나 떼느냐에 따라 가게에 돌아오는 몫은 달라져요.",
      feature: {
        type: "timeline",
        title: "결제 버튼에서 가게 통장까지",
        points: [
          { label: "고객 접점", description: "월마트 앱과 웹에서 애플페이 옵션이 사라졌다는 보도가 나왔어요." },
          { label: "가맹점 정산", description: "우리금융과 쿠팡이 결제·정산에서 협력할 계획이라는 보도가 나왔어요." },
        ],
      },
      sections: [
        {
          heading: "월마트와 쿠팡 소식은 어디가 다를까요?",
          body: "월마트에 관한 기사 두 건은 앱과 웹에서 애플페이 버튼이 빠진 같은 일을 다뤘어요. 여기서 확인할 수 있는 건 손님의 결제 수단이 달라졌다는 점이에요. 우리금융과 쿠팡 소식은 앞으로 결제와 정산을 함께 하겠다는 계획이에요. 이쪽에서는 판매자의 입금일과 수수료가 어떻게 달라질지 궁금해요.",
        },
        {
          heading: "얼마나 일찍, 얼마를 받을까요?",
          body: "비자는 기존 카드망에 USDC로 정산하는 방식을 더했어요. 손님이 쓰는 카드는 그대로여도 결제 뒤에 돈을 보내는 길은 바뀔 수 있는 거죠. 새 방식이 가게에 이득이 되려면 입금일과 함께 환전·환불 비용까지 뺀 금액을 봐야 해요. 또 결제가 번거로워져 주문을 포기하는 손님이 늘지는 않는지도 궁금해요. 쿠팡의 협력 계획이나 월마트의 화면 변경만으로는 그 결과까지 알 수 없어요.",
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
      title: "삼성이 만든 새 메모리, 언제부터 고객이 쓸 수 있을까요?",
      subtitle: "CXL의 고객 도입 시점",
      intro: "CXL은 서버에 메모리를 더 연결할 수 있게 해주는 기술이에요. 삼성이 칩을 내놓더라도 고객이 쓰는 서버에 맞아야 주문으로 이어져요. 양산 예정일만으로 이 시장이 언제 열릴지 짚기 어려운 이유예요.",
      feature: {
        type: "timeline",
        title: "두 시점에 공개된 CXL 일정",
        points: [
          { label: "2026년 7월 글", description: "삼성 CXL 3.2의 연말 양산 계획을 소개했어요." },
          { label: "2026년 11월 기사 제목", description: "2027년 초에 샘플을 공급하고 하반기에 양산한다는 일정을 전했어요." },
        ],
      },
      sections: [
        {
          heading: "7월과 11월에 나온 일정을 나란히 보면",
          body: "7월 글에는 삼성 CXL 3.2를 연말에 양산할 계획이라고 나왔어요. 11월 기사 제목에는 2027년 초에 샘플을 공급하고 하반기에 양산한다고 적혀 있어요. 날짜만 보면 미뤄진 듯하죠. 다만 같은 제품을 같은 고객에게 공급하는 일정인지, 두 자료에서 말하는 양산의 기준이 같은지는 확인되지 않았어요.",
        },
        {
          heading: "샘플을 받아 본 고객이 다시 주문할까요?",
          body: "HBM4 때도 고객 시험과 인증, 양산 출하 소식은 따로 나왔어요. CXL 역시 호환되는 서버가 실제로 출하되고 고객 인증을 마친 뒤에 볼 게 하나 더 있어요. 같은 고객이 다시 주문하는지예요. 시험 삼아 써 본 부품을 계속 구매할 만큼 쓸모가 있었는지는 그때 좀 더 분명해져요.",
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
      title: "중국차 업체가 배를 늘리면 현대글로비스의 일감은 줄까요?",
      subtitle: "자체 선대가 비우는 항로",
      intro: "자동차 회사가 배를 사도 필요한 날에 꼭 그 항구에 배가 와 있는 건 아니에요. 유럽으로 차를 보내야 하는데 자기 배가 다른 항로를 돌고 있다면 외부 선사에 자리가 있는지 묻게 되죠. 현대글로비스의 기회도 어느 항로에서 이런 일이 얼마나 자주 생기는지에 달려 있어요.",
      feature: {
        type: "timeline",
        title: "계획에서 실제 선적까지",
        points: [
          { label: "2024년 계획", description: "당시 BYD가 계획한 배 8척으로 1년에 실을 수 있는 물량은 약 20만 대였어요." },
          { label: "2026년 11월 관측", description: "중국 자동차 업체가 현대글로비스에 배를 빌릴 수 있는지 물었다는 보도가 나왔어요." },
        ],
      },
      sections: [
        {
          heading: "배 여덟 척과 수출 목표 사이",
          body: "2024년 글에 따르면 BYD가 계획한 배 여덟 척은 1년에 약 20만 대를 실을 수 있었어요. 당시 회사가 내건 2026년 수출 목표는 75만 대였죠. 두 수의 차이는 55만 대지만, 그만큼을 외부 선사가 맡게 된다고 계산하긴 어려워요. 목표를 실제로 얼마나 채울지, 어느 항구에 언제 차를 보내야 할지가 남아 있으니까요.",
        },
        {
          heading: "같은 항로에서 다시 배를 찾을까요?",
          body: "11월에는 중국 자동차 업체가 현대글로비스에 배를 빌릴 수 있는지 문의했다는 보도가 나왔어요. 기사 제목만으로는 문의한 곳이 BYD였는지, 실제로 차를 실었는지 알 수 없어요. 자체 선박을 더 투입한 뒤에도 같은 항로에서 외부 배를 계속 쓴다면, 그때는 현대글로비스가 꾸준히 맡을 일감으로 볼 근거가 생겨요.",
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
