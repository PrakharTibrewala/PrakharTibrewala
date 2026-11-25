const { chromium } = require('playwright');
const fs=require('fs');
(async () => {
  const targets = JSON.parse(fs.readFileSync(process.argv[2]));
  const b = await chromium.launch(); const res={};
  for (const [name,url] of Object.entries(targets)) {
    const ctx = await b.newContext({viewport:{width:1400,height:1000}, userAgent:'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'});
    const p = await ctx.newPage(); const hosts={}, failed={}, api=new Set();
    ctx.on('request', r=>{ try{ const h=new URL(r.url()).host; hosts[h]=(hosts[h]||0)+1; if(['xhr','fetch'].includes(r.resourceType())) api.add(r.method()+' '+r.url().slice(0,200)); }catch(e){} });
    ctx.on('requestfailed', r=>{ try{ const h=new URL(r.url()).host; failed[h]=(r.failure()||{}).errorText; }catch(e){} });
    let status=null, err=null;
    try { const resp = await p.goto(url, {waitUntil:'domcontentloaded', timeout:60000}); status=resp&&resp.status(); await p.waitForLoadState('networkidle',{timeout:25000}).catch(()=>{}); await p.waitForTimeout(3000); } catch(e){ err=String(e).slice(0,200); }
    let files=[], title='', text='';
    try { files = await p.$$eval('a[href]', as=>as.map(a=>[a.innerText.trim().replace(/\s+/g,' ').slice(0,80), a.href]).filter(([t,h])=>/\.(xlsx?|xlsb|zip|pdf|csv)(\?|$)/i.test(h)));
          title = await p.title(); text = (await p.evaluate(()=>document.body.innerText)).replace(/\s+/g,' ').slice(0,400); } catch(e){}
    res[name]={url,status,err,title,n_files:files.length,files:files,failed_hosts:failed,hosts:Object.keys(hosts),api:[...api].slice(0,25),text};
    console.error(name, status, files.length, Object.keys(failed).join(','));
    await ctx.close();
  }
  fs.writeFileSync(process.argv[3], JSON.stringify(res,null,1)); await b.close();
})();
