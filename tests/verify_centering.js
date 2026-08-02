/* Is each tab centred in the space left of the rail, or shoved against it?
   Measured, not eyeballed: for every tab at every width, compare the gutter
   between the rail and the content to the gutter between the content and the
   window. Symmetric means centred.

   This exists because the bug it catches is invisible at the width you are
   most likely to test at. main has a max-width, so below roughly 1660px the
   content never reaches its cap and centring cannot be observed either way.
   Above it, a missing auto margin pins every page to the rail and leaves a
   third of a 2560px screen empty. Checking one width proves nothing; the
   widths below straddle the cap deliberately.

   Run:  node tests/verify_centering.js        (expects the app on :8123)  */
const { spawn } = require('child_process'); const fs=require('fs'); const PORT=9377;
const OUT=process.env.OUT_DIR || '/tmp';
const chrome=spawn('google-chrome',['--headless=new','--disable-gpu','--no-sandbox',
  `--remote-debugging-port=${PORT}`,'--user-data-dir=/tmp/ctr-'+Date.now(),'about:blank']);
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const WIDTHS=[1366,1440,1728,1920,2560];
const TABS=['upload','documents','integrations','lineage','semantic','quality',
            'policies','access','audit'];
let pass=0, fail=0;
const ck=(n,c,g)=>{ if(c){pass++;} else {fail++;console.log('  FAIL  '+n+'   '+JSON.stringify(g));} };

(async()=>{ await sleep(2500);
  const l=await(await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
  const ws=new WebSocket(l.find(t=>t.type==='page').webSocketDebuggerUrl);
  let id=0;const w=new Map();
  ws.onmessage=e=>{const m=JSON.parse(e.data);if(w.has(m.id)){w.get(m.id)(m);w.delete(m.id);}};
  await new Promise(r=>ws.onopen=r);
  const send=(m,p={})=>new Promise(r=>{const i=++id;w.set(i,r);ws.send(JSON.stringify({id:i,method:m,params:p}));});
  const ev=async x=>(await send('Runtime.evaluate',{expression:x,awaitPromise:true,returnByValue:true})).result?.result?.value;
  await send('Page.enable');await send('Runtime.enable');
  await send('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false});
  await send('Page.navigate',{url:'http://localhost:8123/'}); await sleep(3000);
  await ev(`localStorage.setItem('pfg_intro_seen_v1','1');
            document.getElementById('intro').classList.remove('on');
            document.body.classList.remove('locked')`);
  // Warm every tab once so their loaders have run and widths are final.
  for(const t of TABS){ await ev(`showTab('${t}')`); await sleep(900); }

  for(const W of WIDTHS){
    await send('Emulation.setDeviceMetricsOverride',{width:W,height:1000,deviceScaleFactor:1,mobile:false});
    await sleep(500);
    console.log(`\n=== ${W}px ===`);
    for(const t of TABS){
      await ev(`showTab('${t}')`); await sleep(450);
      const m = await ev(`(()=>{
        const rail=document.querySelector('header').getBoundingClientRect();
        const main=document.querySelector('main').getBoundingClientRect();
        const sec =document.getElementById('${t}').getBoundingClientRect();
        const cs=getComputedStyle(document.querySelector('main'));
        // clientWidth, NOT innerWidth: innerWidth counts the scrollbar, so a
        // tall tab measured 15px narrower on the right and read as off-centre
        // when it was not. Three tabs "failed" on nothing but their height.
        const vw = document.documentElement.clientWidth;
        return {railW:Math.round(rail.width),
                mainL:Math.round(main.left), mainR:Math.round(vw-main.right),
                secL:Math.round(sec.left),   secR:Math.round(vw-sec.right),
                maxw:cs.maxWidth, ml:cs.marginLeft, mr:cs.marginRight, vw};
      })()`);
      // The content should sit centred in the area right of the rail. Compare
      // the space on its left (excluding the rail) to the space on its right.
      const leftGut  = m.secL - m.railW;
      const rightGut = m.secR;
      const skew = Math.abs(leftGut - rightGut);
      const ok = skew <= 2;
      console.log(`  ${ok?'PASS':'FAIL'}  ${t.padEnd(13)} gutters L=${String(leftGut).padStart(4)} `
                + `R=${String(rightGut).padStart(4)}  skew=${skew}`);
      ck(`${t}@${W}`, ok, {leftGut,rightGut,...m});
    }
  }

  await send('Emulation.setDeviceMetricsOverride',{width:1920,height:1400,deviceScaleFactor:1,mobile:false});
  await ev(`showTab('documents')`); await sleep(1200);
  let r=await send('Page.captureScreenshot',{captureBeyondViewport:true});
  fs.writeFileSync(`${OUT}/center_1920.png`, Buffer.from(r.result.data,'base64'));
  await ev(`showTab('lineage')`); await sleep(1500);
  r=await send('Page.captureScreenshot',{captureBeyondViewport:true});
  fs.writeFileSync(`${OUT}/center_1920_lineage.png`, Buffer.from(r.result.data,'base64'));

  console.log(`\n${pass} passed, ${fail} failed`);
  chrome.kill(); process.exit(fail?1:0);
})().catch(e=>{console.error(e);chrome.kill();process.exit(1);});
