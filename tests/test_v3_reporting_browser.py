"""Exercise report selection, archive isolation and populated native results in Chromium."""

import functools
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

from test_integrated_public_viewer import BundleHandler, CHROME, DIST, DIST_BASE


@unittest.skipUnless(
    CHROME and os.getenv("FORECAST_PUBLIC_UI_DIST") and (DIST / "index.html").exists(),
    "requires an external candidate bundle and Chromium",
)
class ReportingBrowserTests(unittest.TestCase):
    def test_round_trip_and_delayed_archive(self):
        setup = """
        const getAsset=window.fetch.bind(window);
        if(location.pathname.startsWith('/v4/'))localStorage.setItem('gant.v4.last-insight-route','/market-insights');
        let resolveFirst;
        window.statsQueries=[];
        window.caseQueries=[];
        window.roundQueries=[];
        window.directoryRequests=0;
        window.pulseRequests=0;
        window.releaseFirst=()=>resolveFirst?.();
        const json=(value)=>new Response(JSON.stringify(value),{headers:{'content-type':'application/json'}});
        const row={ticker:'NVDA',market:'us',id:1,data_session:'2026-11-24',status:'pending',forecast_probabilities:{single:.39}};
        const latest={...row,id:201};
        const added={...row,id:203,data_session:'2026-11-25'};
        const other={...row,ticker:'WMT',id:202,data_session:'2026-11-21'};
        const report=id=>({ticker:'NVDA',id,created_at:'2026-11-24T03:00:00Z',scheduled_cycle:id,final_trade_decision:'회차 판단 '+id});
        window.fetch=async (url, options)=>{
          const u=new URL(url,location.href),p=u.pathname;
          if(p==='/v4/data/report-pulse') {
            window.pulseRequests++;
            const here='2026-11-24T03:00:00Z', prior='2026-11-20T03:00:00Z';
            const pair=(ticker,id,status,a,b,at)=>({ticker,report_count:2,latest_at:at,status,
              previous:{id:id-1,at:prior,cycle:1,decision:a},current:{id,at,cycle:2,decision:b},
              reason:ticker+' 이번 회차 근거'});
            return json({as_of:here,rows:[pair('NVDA',8,'changed','HOLD','BUY',here),
              pair('WMT',9,'changed','HOLD','SELL','2026-11-23T03:00:00Z'),
              pair('MSFT',12,'unchanged','HOLD','HOLD','2026-11-22T03:00:00Z')]});
          }
          if(p==='/api/forecast-tickers'){window.directoryRequests++;return json([directoryRequests>=3 ? added : latest,other]);}
          if(p==='/v4/data/research-pick')return json({case_id:null,reason:'empty',verified_at:null,comparison:null});
          if(p==='/v4/data/performance-commentary')return json({commentary:null});
          if(p==='/api/cases') {
            if(u.searchParams.has('ticker')){
              window.roundQueries.push(Object.fromEntries(u.searchParams));
              if(u.searchParams.get('ticker')==='WMT')return json([other]);
              const rounds=Array.from({length:201},(_,i)=>({...latest,id:201-i}));
              if(directoryRequests>=3)rounds.unshift(added);
              return json(rounds.filter(r=>r.id < Number(u.searchParams.get('before_id') || Infinity)).slice(0,200));
            }
            window.caseQueries.push(Object.fromEntries(u.searchParams));
            return json(u.searchParams.get('from_date')==='2026-11-05' ? [] : [row]);
          }
          if(p==='/api/cases/1' || p==='/api/cases/201' || p==='/api/cases/203'){
            const id=Number(p.split('/').at(-1));
            return json({...(id===203 ? added : row),id,arms:[{method:'single',status:'published',probability:id===1?.28:.39}],snapshot:{}});
          }
          if(p==='/api/report-sources/8') await new Promise(r=>resolveFirst=r);
          if(p.startsWith('/api/report-sources/')) {
            const id=Number(p.split('/').at(-1)), date='2026-11-24T03:00:00Z';
            const items=[{title:'회차 자료 '+id,publisher:'테스트 매체',url:'https://example.org/post',
              published_at:date,first_seen_at:date}];
            items.push({...items[0],title:"추가 자료 "+id,url:'https://example.org/more/'+id});
            const news_evidence=id===7 ? {version:1,status:'available',as_of:'2026-11-23T00:00:00Z',
              items:Array.from({length:42},(_,i)=>({...items[0],ref:'N'+(i+1),url:'https://example.org/frozen/'+i,
                source:i%2 ? 'last30days agent export' : 'Google News RSS',title:i===41 ? '인용된 제목' : '입력에만 보관된 제목 '+i})),
              analyst_cited:['N42'],decision_cited:['N42']} : null;
            return json({id,ticker:'NVDA',as_of:date,issues:{status:'available',items},last30days:{status:'uncollected',items:[]},news_evidence});
          }
          if(p==='/workspace-api/reports/tickers')return json([{ticker:'NVDA',report_count:2,latest_at:'2026-11-24T03:00:00Z'}]);
          if(p==='/workspace-api/reports')return json([report(8),report(7)]);
          if(p==='/api/status')return json({tickers:[{ticker:'NVDA',market:'us',classification:{asset_class:'equity',sector:'technology'}}],progress:{phase:'idle'}});
          if(p==='/api/stats'){
            window.statsQueries.push(Object.fromEntries(u.searchParams));
            if(window.holdStats){
              window.holdStats=false;
              const ok=await new Promise(resolve=>window.respondStats=resolve);
              window.respondStats=null;
              if(!ok)return new Response('',{status:503});
            }
            const r={control:'baseline',treated:'single',method:'single',n:3,control_brier:.24,treated_brier:.2,improvement:.04,lower:.4,upper:.6,mean_probability:.51,observed_rate:.67};
            return json({comparisons:[r],reference_comparisons:[],calibration:[r],sector_by_basis:[],counts:{matured:u.searchParams.has('from_date')?2:3},sector_coverage:{}});
          }
          if(p.startsWith('/workspace-api/'))return json({});
          return getAsset(url,options);
        };
        """
        verify = """
        (async()=>{
          const wait=async (fn)=>{for(let i=0;i<200;i++){if(fn())return;await new Promise(r=>setTimeout(r,30));}throw Error(location.hash+' '+document.querySelector('main')?.innerText.slice(-120));}
          const q=s=>document.querySelector(s);
          const v4=location.pathname.startsWith('/v4/');
          const visibleTitle=text=>document.querySelectorAll('main h1').length===1 &&
            q('main h1').textContent===text && q('main h1').getBoundingClientRect().height>18;
          const researchTab=()=>[...document.querySelectorAll('.phone-tabs a,.desk-tabs a')]
            .find(a=>a.textContent.trim()==='연구' && a.getBoundingClientRect().width>0);
          try {
            location.hash='#/reports';
            await wait(()=>q('.round-picker button'));
            const reportTabs=()=>[...document.querySelectorAll('.report-kind button')];
            const selected=()=>q('.report-kind [aria-pressed=true]')?.textContent;
            if(reportTabs().map(b=>b.textContent).join('|')!=='분석 리포트|확률 예측' ||
               selected()!=='분석 리포트' || q('.forecast-reports') || caseQueries.length || directoryRequests)throw Error('report list default');
            if(location.pathname.startsWith('/v4/')){
              const focus=()=>q('.feature'), list=()=>[...document.querySelectorAll('.publication-link')];
              if(pulseRequests!==1 || !focus()?.innerText.includes('NVDA 이번 회차 근거') ||
                !q('.feature a[href="#/reports/nvda?report=8"]') || !q('.feature a[href="#/reports/nvda?report=7"]') ||
                q('.reading.prior strong').textContent!=='관망' || q('.reading.now strong').textContent!=='매수')throw Error('verified pair missing');
              document.querySelectorAll('.switch-items button')[1].click();
              await wait(()=>q('.reading.now strong')?.textContent==='매도' && q('.feature a[href="#/reports/wmt?report=9"]'));
              const filters=[...document.querySelectorAll('.comparison-filter button')];
              filters[2].click();
              await wait(()=>list().length===1 && list()[0].hash==='#/reports/msft');
              filters[0].click();
              const search=q('.desk-search input');
              search.value='MSFT';search.dispatchEvent(new Event('input',{bubbles:true}));
              await wait(()=>focus()?.innerText.includes('이번 회차 판단 유지') && q('.steady') && !q('.switchboard'));
              search.value='';search.dispatchEvent(new Event('input',{bubbles:true}));
              await wait(()=>list().length===3);
              if(pulseRequests!==1 || directoryRequests)throw Error('filters fetched data');
            }
            reportTabs()[1].click();
            await wait(()=>q('.forecast-reports a[href="#/research/201"]')?.textContent.includes('39.0%'));
            if(document.querySelectorAll('.forecast-reports a').length!==2 || q('.forecast-reports').textContent.includes('더 보기'))throw Error('ticker directory');
            if(selected()!=='확률 예측' || q('.report-directory'))throw Error('mixed report types');
            const ledger=q('.forecast-reports'), estimate=q('.forecast-reports .figure strong');
            const swatch=document.createElement('span');
            swatch.style.cssText='color:var(--fl-forecast);background-color:var(--fl-surface)';
            ledger.append(swatch);
            if(getComputedStyle(ledger).backgroundColor!==getComputedStyle(swatch).backgroundColor ||
              getComputedStyle(estimate).color!==getComputedStyle(swatch).color) throw Error('forecast ledger theme');
            swatch.remove();
            q('.forecast-reports button[aria-label="확률 예측 새로고침"]').click();
            await wait(()=>directoryRequests===2 && !q('.forecast-reports .refresh').disabled);
            q('.forecast-reports a').click();
            await wait(()=>q('.evidence h2')?.textContent.includes('엔비디아') && q('#forecast-round')?.textContent.includes('201회차'));
            q('#forecast-round').click();
            await wait(()=>document.querySelectorAll('[role=option]').length===201);
            const oldest=[...document.querySelectorAll('[role=option]')].at(-1);
            if(oldest.textContent.trim()!=='1회차 · 2026-11-24' || !roundQueries.some(p=>p.before_id==='2' && p.ticker==='NVDA'))throw Error('full ticker-specific history');
            oldest.click();
            await wait(()=>location.hash==='#/research/1' && q('.headline strong')?.textContent.includes('28.0%') && q('#forecast-round')?.textContent.includes('1회차'));
            history.back();
            await wait(()=>location.hash==='#/research/201' && q('#forecast-round')?.textContent.includes('201회차') && q('.headline strong')?.textContent.includes('39.0%'));
            history.back();
            await wait(()=>selected()==='확률 예측' && q('.forecast-reports a'));
            if(directoryRequests!==2 || roundQueries.length!==2)throw Error('fresh ticker directory or prior rounds refetched');
            q('.forecast-reports .refresh').click();
            await wait(()=>q('.forecast-reports a[href="#/research/203"]'));
            q('.forecast-reports a').click();
            await wait(()=>q('#forecast-round')?.textContent.includes('202회차 · 2026-11-25'));
            if(roundQueries.length!==4 || roundQueries.at(-1)?.before_id!=='3')throw Error('new publication did not revalidate ticker history once');
            history.back();
            await wait(()=>selected()==='확률 예측' && q('.forecast-reports a'));
            reportTabs()[0].click();
            await wait(()=>q('.round-picker button'));
            const expectedControlHeight = matchMedia('(max-width: 767px)').matches ? 44 : 42;
            for (const selector of ['.desk-search','.report-kind button','.round-picker button']) {
              const element=q(selector), box=element.getBoundingClientRect();
              if (Math.abs(box.height-expectedControlHeight)>1 || parseFloat(getComputedStyle(element).borderRadius)<12)
                throw Error(selector+' control '+box.height+' / '+getComputedStyle(element).borderRadius);
            }
            q('.round-picker button').click();
            await wait(()=>q('.rounds a[href$="report=8"]'));
            q('.rounds a[href$="report=8"]').click();
            await wait(()=>q('#cycle-select') && q('.archive') && resolveFirst);
            q('#cycle-select').click(); await wait(()=>q('[role=option][aria-selected=false]'));
            q('[role=option][aria-selected=false]').click(); await wait(()=>q('.archive')?.innerText.includes('회차 자료 7'));
            const [emptyArchive,newsArchive]=document.querySelectorAll('.archive .source');
            const delivered=q('.archive .news-input');
            if(!delivered?.innerText.includes('입력 기준') || !delivered.innerText.includes('인용된 제목') ||
               !delivered.innerText.includes('최종 판단 인용 1건') || delivered.innerText.includes('입력에만 보관된 제목'))
              throw Error('saved references and citations');
            delivered.querySelector('button').click();
            await wait(()=>delivered.innerText.includes('입력에만 보관된 제목'));
            if(delivered.querySelectorAll('article').length!==42 || !delivered.querySelector('article').innerText.includes('N42') ||
               !delivered.querySelector('article').innerText.includes('뉴스 분석가 인용'))
              throw Error('all delivered headlines');
            delivered.querySelector('button').click();
            const expand=newsArchive.querySelector('h4 > button[aria-expanded="false"]');
            if(!emptyArchive.querySelector('h4')?.textContent.includes('last30days') ||
               !emptyArchive.textContent.includes('0건') || emptyArchive.querySelector('button') ||
               !expand?.textContent.includes('뉴스') || !expand.textContent.includes('2건') ||
               newsArchive.querySelectorAll('button').length!==1 || newsArchive.querySelectorAll('.item').length!==1)throw Error('archive group preview');
            if(!(q('.desk-conclusion').compareDocumentPosition(q('.archive')) & Node.DOCUMENT_POSITION_FOLLOWING))throw Error('conclusion not first');
            expand.focus();
            if(document.activeElement!==expand || expand.tabIndex!==0 || expand.getBoundingClientRect().height<44)throw Error('archive header hit target or focus');
            expand.click(); await wait(()=>newsArchive.querySelectorAll('.item').length===2);
            const extra=newsArchive.querySelector('a[href="https://example.org/more/7"]');
            if(expand.getAttribute('aria-expanded')!=='true' || !extra?.textContent.includes('추가 자료 7') ||
               extra.target!=='_blank' || !extra.relList.contains('noopener'))throw Error('expanded archive links');
            expand.click(); await wait(()=>newsArchive.querySelectorAll('.item').length===1);
            if(expand.getAttribute('aria-expanded')!=='false' || !newsArchive.querySelector('.item').textContent.includes('회차 자료 7'))throw Error('collapse keeps archive preview');
            releaseFirst(); await new Promise(r=>setTimeout(r,100));
            if(q('.archive').innerText.includes('회차 자료 8'))throw Error('stale archive');
            window.holdStats=true;
            if(v4){
              if(researchTab()?.hash!=='#/results')throw Error('research tab destination');
              researchTab().click();
            }else location.hash='#/results';
            await wait(()=>window.respondStats && q('.review .pending[role=status]') && q('.refresh:disabled'));
            if(v4 && (!visibleTitle('예측 성과') || researchTab().getAttribute('aria-current')!=='location'))
              throw Error('results heading or selected tab');
            if(q('.review .counts') || q('.refresh').getAttribute('aria-busy')!=='true')throw Error('false initial results');
            window.respondStats(true);
            if(v4){
              await wait(()=>q('.raw-statistics > summary'));
              q('.raw-statistics > summary').click();
            }
            await wait(()=>q('.review')?.innerText.includes('0.240 → 0.200') && !q('.refresh').disabled);
            const refreshBox=q('.refresh').getBoundingClientRect();
            window.holdStats=true;
            q('.refresh').click();
            await wait(()=>window.respondStats && q('.refresh:disabled'));
            if(!q('.review').innerText.includes('0.240 → 0.200') ||
                q('.refresh').getBoundingClientRect().width!==refreshBox.width)throw Error('refresh layout/data changed');
            window.respondStats(false);
            await wait(()=>q('.review [role=alert]')?.innerText.includes('마지막 조회') && !q('.refresh').disabled);
            if(!q('.review').innerText.includes('0.240 → 0.200'))throw Error('discarded previous stats');
            q('.refresh').click();
            await wait(()=>!q('.review [role=alert]') && !q('.refresh').disabled);
            const before=statsQueries.length, trigger=q('.review .range-trigger');
            trigger.click();
            await wait(()=>q('.range-dialog[open] .navigation'));
            q('.range-dialog [aria-label="연도와 월 선택"]').click();
            await wait(()=>q('.range-dialog input'));
            const year=q('.range-dialog input');
            year.value='2026'; year.dispatchEvent(new Event('input',{bubbles:true}));
            [...document.querySelectorAll('.range-dialog .months button')].find(b=>b.textContent==='11월').click();
            await wait(()=>q('[data-day="2026-11-23"]'));
            q('[data-day="2026-11-23"]').click(); await Promise.resolve();
            if(statsQueries.length!==before || !q('.range-dialog[open]'))throw Error('draft committed');
            q('[data-day="2026-11-01"]').click();
            await wait(()=>q('.counts')?.innerText.includes('2') && statsQueries.at(-1)?.from_date==='2026-11-01');
            if(statsQueries.at(-1).to_date!=='2026-11-23' || q('.range-dialog[open]') ||
              !location.hash.includes('to_date=2026-11-23'))throw Error('reversed range');
            trigger.click(); q('[data-day="2026-11-01"]').click(); q('[data-day="2026-11-01"]').click();
            await wait(()=>statsQueries.at(-1)?.to_date==='2026-11-01');
            location.hash='#/observe'; await wait(()=>q('.review tbody')?.innerText.includes('정보기술'));
            location.hash='#/research/1?market=us&from_date=2026-11-01';
            await wait(()=>q('.evidence h2')?.textContent.includes('엔비디아'));
            if(v4 && (!visibleTitle('연구 사례') || !researchTab().hasAttribute('aria-current')))
              throw Error('case detail heading or selected tab');
            q('.choose').click();
            const openCalendar=()=>q('dialog[open] .range-trigger').click();
            const day=value=>q('.range-dialog[open] [data-day="'+value+'"]');
            openCalendar();await wait(()=>day('2026-11-03'));
            const listBefore=caseQueries.length;
            day('2026-11-03').click();day('2026-11-01').click();
            await wait(()=>document.activeElement.matches('dialog[open] .range-trigger') && caseQueries.at(-1)?.to_date==='2026-11-03');
            if(caseQueries.length!==listBefore+1)throw Error('duplicate detail-to-list request');
            openCalendar();await wait(()=>day('2026-11-05'));
            day('2026-11-05').click();day('2026-11-05').click();
            await wait(()=>caseQueries.at(-1)?.from_date==='2026-11-05' && q('dialog[open]')?.innerText.includes('공개된 연구 사례가 없습니다'));
            if(caseQueries.length!==listBefore+2 || caseQueries.at(-1)?.to_date!=='2026-11-05')throw Error('same-path range did not refetch once');
            if(v4){
              q('.research-desk dialog[open] .close').click();
              await wait(()=>q('.blank h2'));
              if(!visibleTitle('연구 사례') || q('#workspace-drawer a[href="#/research"]')?.textContent.trim()!=='연구 사례')
                throw Error('empty case page or case menu');
              location.hash='#/about';
              await wait(()=>visibleTitle('서비스 소개'));
              const guide=q('.service-guide');
              const topics=[...guide.querySelectorAll('details')];
              if(topics.length!==5 || !topics[0].open || topics.slice(1).some(topic=>topic.open) ||
                guide.querySelector('.start')?.hash!=='#/dashboard')throw Error('feature guide');
              for(const topic of topics.slice(1))topic.querySelector('summary').click();
              const routes=[...guide.querySelectorAll('dt a')].map(a=>a.hash || a.pathname);
              if(routes.join('|')!==['#/results','#/research','#/observe','#/reports','#/reports?tab=forecast',
                '/v4/market-insights','#/columns','#/portfolio','#/positions','#/reflections','#/retrospective',
                '#/schedules','#/live'].join('|'))throw Error('guide destinations');
              guide.querySelector('a[href="#/reports?tab=forecast"]').click();
              await wait(()=>selected()==='확률 예측');
              const dockInsight=q('.phone-tabs a:nth-child(4)');
              for(const deep of ['#/market-insights/2026-12-03/memory','#/columns/123']){
                location.hash=deep;
                await wait(()=>dockInsight.getAttribute('aria-current')==='location');
                if(dockInsight.hash!=='#/columns')throw Error('insight dock reused remembered route');
                dockInsight.click();
                await wait(()=>location.hash==='#/columns');
              }
            }
            if(document.documentElement.scrollWidth>innerWidth)throw Error('horizontal overflow');
            document.body.innerHTML='<output id="pass">verified</output>';
          }catch(e){document.body.innerText='report-test '+e;}
        })();
        """

        class Handler(BundleHandler):
            def do_GET(self):
                if self.path != DIST_BASE:
                    return super().do_GET()
                page = (DIST / "index.html").read_text(encoding="utf8")
                page = page.replace(
                    "<head>",
                    '<head><meta name="forecast-console-access" content="public-readonly"><script>'
                    + setup
                    + "</script>",
                )
                raw = page.replace(
                    "</body>", "<script>" + verify + "</script></body>"
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *_):
                pass

        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Handler, directory=str(DIST))
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            for width in (360, 393, 1440):
                with (
                    self.subTest(width=width),
                    tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile,
                ):
                    args = [
                        CHROME,
                        "--headless=new",
                        "--disable-gpu",
                        "--no-first-run",
                        "--no-proxy-server",
                        "--virtual-time-budget=15000",
                        f"--window-size={width},900",
                        f"--user-data-dir={profile}",
                        "--dump-dom",
                        f"http://127.0.0.1:{server.server_port}{DIST_BASE}",
                    ]
                    dom = subprocess.run(
                        args,
                        capture_output=True,
                        timeout=50,
                        encoding="utf8",
                        errors="replace",
                        check=True,
                    ).stdout
                    self.assertIn('<output id="pass">verified</output>', dom[-700:])
        finally:
            server.shutdown()
            server.server_close()
