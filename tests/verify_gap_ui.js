const { spawn } = require('child_process'); const PORT=9340;
const chrome=spawn('google-chrome',['--headless=new','--disable-gpu','--no-sandbox',
  `--remote-debugging-port=${PORT}`,'--user-data-dir=/tmp/v12-'+Date.now(),'about:blank']);
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{ await sleep(2500);
  const l=await(await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
  const ws=new WebSocket(l.find(t=>t.type==='page').webSocketDebuggerUrl);
  let id=0;const w=new Map();
  ws.onmessage=e=>{const m=JSON.parse(e.data);if(w.has(m.id)){w.get(m.id)(m);w.delete(m.id);}};
  await new Promise(r=>ws.onopen=r);
  const send=(m,p={})=>new Promise(r=>{const i=++id;w.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p}));});
  const ev=async x=>(await send('Runtime.evaluate',{expression:x,awaitPromise:true,returnByValue:true})).result?.result?.value;
  await send('Page.enable');await send('Runtime.enable');
  await send('Page.navigate',{url:'http://localhost:8123/#integrations'}); await sleep(3500);
  // Visit each tab the way a person would, so its loader actually runs.
  for(const tab of ['integrations','semantic','quality','access']){
    await ev(`showTab('${tab}')`); await sleep(2500);
  }
  await ev(`document.querySelectorAll('section').forEach(s=>s.classList.add('active'))`);
  await sleep(800);
  const GAPS = [
    [1,'connectors',        `document.getElementById('srcrows').children.length >= 30`],
    [2,'transactional',     `document.getElementById('srcrows').textContent.includes('transactional')`],
    [3,'scheduled sync',    `document.getElementById('srcrows').textContent.includes('nightly')`],
    [4,'entity taxonomy',   `document.getElementById('taxrows').children.length >= 5`],
    [5,'embeddings',        `document.getElementById('quality').textContent.includes('embeddings')`],
    [6,'quality score',     `document.getElementById('qrows').children.length >= 5`],
    [7,'vision on media',   `document.getElementById('quality').textContent.includes('keyframes captioned')`],
    [8,'brand_in partition',`document.getElementById('access').textContent.includes('brand_in')`],
    [9,'console auth',      `document.getElementById('userrows').children.length >= 5`],
    [10,'named identity',   `document.getElementById('access').textContent.includes("contrôle d'accès nominatif")`],
    [11,'semantic model',   `document.getElementById('semelems').children.length >= 6 && document.getElementById('semgrain').children.length >= 5`],
    [12,'write-back gate',  `document.getElementById('actrows').children.length >= 3`],
  ];
  let pass=0;
  for(const [n,label,expr] of GAPS){
    const ok = await ev(expr);
    console.log(`  ${ok?'PASS':'FAIL'}  gap ${String(n).padStart(2)}  ${label}`);
    if(ok) pass++;
  }
  console.log(`\n  ${pass}/12 gaps represented in the UI`);
  console.log('  preview badges rendered :', await ev(`document.querySelectorAll('.pvb').length`));
  console.log('  live vs mock separated  :', await ev(`document.querySelector('#semantic .card .badge.b-ready')?.textContent`));
  console.log('  any real fetch from mocks:', await ev(`String(typeof mockTables==='function' && !/fetch|api\\(/.test(mockTables.toString()))`));
  console.log('  nav tabs                :', await ev(`[...document.querySelectorAll('nav button')].map(b=>b.textContent).join(' | ')`));
  console.log('  Claude card in Integrations:', await ev(`!!document.querySelector('#integrations #claudecard')`));
  console.log('  no separate Claude tab  :', await ev(`!document.querySelector('[data-tab="claude"]')`));
  console.log('  sources rows are LIVE   :', await ev(`document.getElementById('srcrows').children.length`));
  console.log('  diagonal stripes        :', await ev(`[...document.styleSheets].flatMap(s=>{try{return [...s.cssRules]}catch(e){return []}}).filter(r=>/repeating-linear-gradient/.test(r.cssText||'')).length`));
  console.log('  Claude tab has connect  :', await ev(`!!document.querySelector('#claude button.big, #claude button')`));
  chrome.kill();process.exit(0);
})().catch(e=>{console.error(e);chrome.kill();process.exit(1);});
