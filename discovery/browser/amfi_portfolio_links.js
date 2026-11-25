const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch(); const ctx = await b.newContext({viewport:{width:1400,height:1000}});
  await ctx.route(/^(?!https:\/\/www\.amfiindia\.com)/, r => r.abort());   // don't load AMC sites, just capture target URL
  const out={}; let lastNav=null; ctx.on('request', r=>{ if(r.isNavigationRequest() && !r.url().startsWith('https://www.amfiindia.com')) lastNav=r.url(); });
  for (const type of ['Monthly Portfolio Disclosure','Fortnightly Portfolio Disclosure','Half Yearly Portfolio Disclosure']) {
    const p = await ctx.newPage();
    await p.goto('https://www.amfiindia.com/online-center/portfolio-disclosure', { waitUntil: 'networkidle', timeout: 90000 });
    await p.locator('[role=combobox]').first().click(); await p.waitForTimeout(600);
    await p.getByRole('option', {name: type}).click(); await p.waitForTimeout(2500);
    const names = await p.$$eval('main .MuiCard-root p', ps=>ps.map(x=>x.innerText.trim()));
    for (const n of names) {
      const [pop] = await Promise.all([ ctx.waitForEvent('page',{timeout:6000}).catch(()=>null), p.getByText(n,{exact:true}).last().click() ]);
      await p.waitForTimeout(700); let u = lastNav; lastNav=null; if (pop) await pop.close();
      (out[n] ||= {})[type.split(' ')[0]] = u;
    }
    await p.close();
  }
  require('fs').writeFileSync('amfi_pd_links.json', JSON.stringify(out,null,1)); console.log(Object.keys(out).length);
  await b.close();
})();
