<script lang="ts">
  import { workspaceHref } from "../lib/workspaceNavigation";
  import WorkspaceIcon from "./WorkspaceIcon.svelte";

  const topics = [
    {
      label: "예측 연구", icon: "research",
      deck: "다섯 거래일 뒤, 어떤 방식의 예측이 실제 주가에 가까웠는지 봐요.",
      features: [
        { label: "예측 성과", route: "/results", text: "‘연구’ 탭의 첫 화면이에요. 같은 사례에서 단독 판단·토론·기억 활용의 성적을 비교해요. 예측 오차 점수(Brier)는 낮을수록 실제 결과에 가까워요." },
        { label: "연구 사례", route: "/research", text: "회사와 회차를 골라 개장 전 발표한 상승 확률과 근거를 읽어요. 첫 거래일 시가보다 다섯째 거래일 종가가 높으면 상승으로 채점해요." },
        { label: "관측 현황", route: "/observe", text: "지금 지켜보는 종목과 수집 진행 상황, 관측이 보류된 이유를 확인해요." },
      ],
    },
    {
      label: "리포트", icon: "reports",
      deck: "종목별 매매 판단과 상승 확률을 회차별로 읽어요.",
      features: [
        { label: "분석 리포트", route: "/reports", text: "AI가 매수·관망·매도 중 어떤 판단을 내렸는지, 직전 회차와 달라진 근거가 무엇인지 읽어요. 실제 모의 체결은 ‘보유·종료 종목’에서 확인해요." },
        { label: "확률 예측", route: "/reports?tab=forecast", text: "회사별 5거래일 상승 확률을 모아 봐요. 종목을 열고 회차를 바꾸면 그때 나온 전망을 다시 볼 수 있어요." },
      ],
    },
    {
      label: "인사이트 · 컬럼인사이트", icon: "columns",
      deck: "여러 글에서 찾은 시장의 흐름과 개별 글의 주장을 읽어요.",
      features: [
        { label: "인사이트", route: "/market-insights", text: "여러 글에서 찾은 산업별 단서를 GANT의 관측 기록과 맞춰 봐요. 어디까지 확인됐고 무엇을 더 지켜봐야 하는지 읽을 수 있어요." },
        { label: "컬럼인사이트", route: "/columns", text: "개별 글의 핵심 주장과 시사점을 읽어요. ‘함께 읽기’에서는 다른 글이 보태는 조건이나 반례, 시간이 지나 확인된 결과를 짚어줘요." },
      ],
    },
    {
      label: "모의 거래", icon: "portfolio",
      deck: "매매 판단을 가상 자금으로 실행하고 결과에서 교훈을 찾아요.",
      features: [
        { label: "포트폴리오", route: "/portfolio", text: "분석 모드는 종목마다 독립된 예산으로 판단을 검증해요. 포트폴리오 모드는 여러 종목이 자금을 공유해 어디에 얼마나 배분했는지도 살펴봐요." },
        { label: "보유·종료 종목", route: "/positions", text: "어떤 종목이 모의계좌에 남아 있고 어떤 거래가 끝났는지 수량과 손익으로 확인해요." },
        { label: "매매 검증", route: "/reflections", text: "종료된 거래의 수익률과 그 거래에서 정리한 교훈을 봐요." },
        { label: "회고 분석", route: "/retrospective", text: "특정 종목과 회차를 되짚으며 당시 판단의 근거가 얼마나 타당했는지 평가한 기록을 읽어요." },
      ],
    },
    {
      label: "분석 예약 · 실시간 실행", icon: "schedules",
      deck: "다음 분석 일정과 지금 진행 중인 분석을 확인해요.",
      features: [
        { label: "분석 예약", route: "/schedules", text: "어떤 종목을 어느 주기로 분석하는지 확인해요." },
        { label: "실시간 실행", route: "/live", text: "차례를 기다리는 종목과 진행 중인 분석 단계를 봐요." },
      ],
      note: "누구나 공개 기록을 읽을 수 있어요. 예약 변경과 분석 실행은 관리자 콘솔에서 해요.",
    },
  ];
</script>

<article class="service-guide" aria-labelledby="service-guide-title">
  <header>
    <div class="guide-heading">
      <h1 id="service-guide-title">서비스 소개</h1>
      <span class="wordmark" aria-hidden="true">GANT</span>
    </div>
    <div class="intro">
      <p class="mission"><strong>GANT는 AI의 주가 예측을 검증하는 연구실이에요.</strong>
        AI가 혼자 판단했을 때, 서로 토론했을 때, 과거 사례를 참고했을 때의 예측을 기록해요.
        같은 종목의 실제 주가와 대조해 어떤 판단이 나았는지 살펴봐요.</p>
      <a class="start" href={workspaceHref("/dashboard")}>
        <span class="start-title"><WorkspaceIcon name="dashboard" size={17} />처음엔 대시보드부터 <WorkspaceIcon name="arrow" size={15} /></span>
        <span>최근 인사이트를 읽고 모의계좌와 분석 진행 상황을 한눈에 볼 수 있어요.</span>
      </a>
    </div>
  </header>
  <section class="topics" aria-label="기능별 안내">
    {#each topics as topic, index (topic.icon)}
      <details open={index === 0}>
        <summary>
          <span class="topic-icon"><WorkspaceIcon name={topic.icon}/></span>
          <span class="summary-copy"><strong>{topic.label}</strong><span>{topic.deck}</span></span>
          <span class="disclosure"><WorkspaceIcon name="chevron" size={16}/></span>
        </summary>
        <dl>
          {#each topic.features as feature}
            <div class="feature">
              <dt><a href={workspaceHref(feature.route)}>{feature.label}</a></dt>
              <dd>{feature.text}</dd>
            </div>
          {/each}
        </dl>
        {#if topic.note}<p class="access">{topic.note}</p>{/if}
      </details>
    {/each}
  </section>
</article>

<style>
  .service-guide {
    width: 100%;
    max-width: 968px;
    margin-inline: auto;
    padding: var(--content-top) clamp(16px, 4.3vw, 44px) 42px;
    color: var(--fl-ink);
    font: 400 15px/1.6 var(--fl-font);
    letter-spacing: -.015em;
    word-break: keep-all;
    overflow-wrap: anywhere;
  }
  h1, p, dl, dt, dd { margin: 0; }
  h1 { font: 740 clamp(27px, 4.5vw, 38px)/1.22 var(--fl-display); letter-spacing: -.04em; }
  .guide-heading { display: flex; align-items: baseline; justify-content: space-between; gap: 16px; }
  .wordmark { color: var(--fl-accent); font: 800 18px/1 var(--fl-display); letter-spacing: -.04em; }
  .intro { display: grid; align-items: end; gap: 20px 34px; margin-block: clamp(22px, 4%, 36px) clamp(24px, 4.5%, 40px); }
  .mission { max-width: 38em; color: var(--fl-muted); }
  .mission strong { display: block; margin-bottom: 6px; color: var(--fl-ink); font: 680 clamp(19px, 2.9vw, 24px)/1.45 var(--fl-display); letter-spacing: -.035em; }
  .start { display: grid; gap: 5px; padding: 12px 16px; border: 1px solid #284437; border-radius: 12px; background: #121d17; color: #d3dfd7; font-size: 14px; text-decoration: none; }
  .start-title { display: flex; align-items: center; gap: 7px; font-weight: 660; font-size: 15px; color: var(--fl-accent); }
  .start-title :global(svg:last-child) { margin-left: auto; }
  .topics { border-top: 1px solid var(--fl-line); }
  details { border-bottom: 1px solid var(--fl-line); }
  summary { display: grid; grid-template-columns: 24px minmax(0,1fr) 16px; align-items: start; gap: 12px; padding: 17px 1px; list-style: none; cursor: pointer; }
  summary::-webkit-details-marker { display: none; }
  summary:focus-visible, a:focus-visible { outline: 2px solid var(--fl-accent); outline-offset: 2px; border-radius: 4px; }
  .topic-icon { display: grid; place-items: start center; padding-top: 4px; color: var(--fl-muted); }
  .summary-copy { display: grid; gap: 3px; color: var(--fl-muted); font-size: 14px; }
  .summary-copy strong { color: var(--fl-ink); font-size: 19px; line-height: 1.45; font-weight: 660; letter-spacing: -.03em; }
  .disclosure { display: grid; place-items: center; align-self: center; color: var(--fl-muted); transform: rotate(90deg); }
  details[open] :is(.topic-icon,.disclosure) { color: var(--fl-accent); }
  details[open] .disclosure { transform: rotate(-90deg); }
  dl { margin: 0 0 18px 36px; }
  .feature { display: grid; gap: 1px 18px; align-items: baseline; padding: 9px 0; }
  .feature + .feature { border-top: 1px solid var(--fl-line); }
  dt, dd, .access { font-size: 14px; }
  dt a { display: inline-block; color: var(--fl-accent); font-weight: 660; text-decoration: underline; text-decoration-color: color-mix(in srgb, currentColor 45%, transparent); text-underline-offset: .23em; }
  dd { color: var(--fl-ink); }
  .access { color: var(--fl-muted); margin: 0 0 21px 36px; }
  @media (min-width: 540px) {
    .feature { grid-template-columns: 7.3em minmax(0,1fr); padding: 10px 0; }
    summary { grid-template-columns: 29px minmax(0,1fr) 16px; }
    dl, .access { margin-left: 41px; }
  }
  @media (min-width: 720px) {
    .intro { grid-template-columns: minmax(0,1.65fr) minmax(0,1fr); }
  }
  @media (hover: hover) {
    summary:hover strong { color: var(--fl-accent); }
    .start:hover { border-color: var(--fl-accent); }
    dt a:hover { text-decoration-color: currentColor; }
  }
  @media (prefers-reduced-motion: no-preference) {
    .disclosure { transition: transform 160ms ease-out; }
  }
</style>
