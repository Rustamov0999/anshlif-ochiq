# Проверка точности в браузере (с пикселями снимка: срастания, текстура). Запуск: dev-сервер (/tmp/dev.py), затем python3 browser_check.py [доп. снимки]
# точность в браузере (с пикселями снимка): все отмеченные точки truth.json
import json,sys
from playwright.sync_api import sync_playwright
url=open('/tmp/dev_url').read().strip()
T=json.load(open('/home/claude/anshlif-app/tests/accuracy/truth.json')); D='/home/claude/anshlif-app/tests/accuracy/'
COMP="(()=>{var r=window.anshlifState();var A={},t=0;r.grains.forEach(g=>{if(g.del||g.group==='не руда')return;A[g.group]=(A[g.group]||0)+g.area;t+=g.area});return Object.keys(A).sort((a,b)=>A[b]-A[a]).slice(0,6).map(k=>k+' '+(100*A[k]/t).toFixed(1)).join(', ')+' | phases '+r.phaseN+' grains '+r.grains.length})()"
extra=sys.argv[1:]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path='/usr/bin/google-chrome',args=['--no-sandbox']); errs=[]
    pg=b.new_page(viewport={'width':1440,'height':900}); pg.on('pageerror',lambda e:errs.append(str(e)))
    pg.goto(url); pg.wait_for_timeout(1200)
    ok=tot=0
    for im in T['images']+[{'f':x,'w0':0,'pts':[]} for x in extra]:
        f=im['f'] if im['f'].startswith('/') else D+im['f']
        pg.evaluate("window.__old = window.anshlifState && window.anshlifState()")
        pg.set_input_files('#f-ppl',f)
        for i in range(160):
            pg.wait_for_timeout(250)
            if pg.evaluate("!!(window.anshlifState && window.anshlifState() && window.anshlifState()!==window.__old)"): break
        pg.wait_for_timeout(800)
        res=pg.evaluate("""(pts)=>{var r=window.anshlifState(); return pts.map(([x,y,m,w0])=>{var s=r.w/w0,X=Math.round(x*s),Y=Math.round(y*s),RAD=m==='ковеллин'?5:12,id=-1;
          for(let rr=0;rr<=RAD&&id<0;rr++)for(let dy=-rr;dy<=rr&&id<0;dy++)for(let dx=-rr;dx<=rr;dx++){const q=r.comp[(Y+dy)*r.w+X+dx];if(q>=0&&!r.grains[q].del){id=q;break;}}
          var g=id>=0?r.grains[id]:null; return [m, g?g.group:null, g?Math.round(g.conf*100):0, g&&g.frag?1:0]})}""", [[x,y,m,im['w0']] for x,y,m in im['pts']])
        for m,gq,c,_ in res:
            tot+=1; ok+= (gq==m); print(('OK  ' if gq==m else 'XATO'), im['f'][:12], m, '->', gq, c)
        print('   ', im['f'][:12], pg.evaluate(COMP))
    print('NATIJA', ok, '/', tot, errs[:3])
    b.close()
