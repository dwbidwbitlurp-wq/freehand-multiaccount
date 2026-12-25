"""Make an offline preview of the exact Auto component, no auth/network needed.

Requires the pinned Freehand 0.1.5 package. This is a component fixture, not a
native Studio screenshot and not a connected account/session.
"""
from pathlib import Path
from importlib.metadata import distribution
from freehand import server

root = Path(__file__).resolve().parents[1]
styles = server.STATIC["/app.css"][0].decode() + "\n" + (root / "wsl/agents/transfer.css").read_text()
dist = distribution("freehand-ai")
license_path = next(dist.locate_file(f) for f in dist.files if str(f).endswith(".dist-info/licenses/LICENSE"))
licenses = license_path.read_text(encoding="utf-8") + "\n\n" + (root / "LICENSE").read_text(encoding="utf-8")
assert "-->" not in licenses
component = (root / "wsl/agents/auto_chat.js").read_text().replace("FH_ACTIVE_SLOT", "2")
button = (root / "wsl/agents/panel.js").read_text().split("function fhButton(", 1)[1].split("\nfunction ", 1)[0]
adapter = r"""
const $=id=>document.getElementById(id);
const el=(tag,cls='',text='')=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text)n.textContent=text;return n;};
const icon=name=>{
 const paths={close:'M6 6L18 18M18 6L6 18',up:'M12 19V5M5 12L12 5L19 12',down:'M12 5V19M5 12L12 19L19 12',activity:'M2 12H7L10 5L14 19L17 12H22'};
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
 svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('width','18');svg.setAttribute('height','18');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.7');svg.setAttribute('stroke-linecap','round');svg.setAttribute('stroke-linejoin','round');
 const path=document.createElementNS(svg.namespaceURI,'path');path.setAttribute('d',paths[name]||paths.activity);svg.append(path);return svg;
};
const guard=fn=>async(...args)=>{try{return await fn(...args);}catch(e){toast(e.message);}};
const openDialog=(build,cls='')=>new Promise(resolve=>{
 const d=el('dialog',cls);document.body.append(d);
 let settled=false;
 function done(value){if(settled)return;settled=true;if(d.open)d.close();d.remove();resolve(value);}
 d.addEventListener('cancel',e=>{e.preventDefault();done(null);});
 d.addEventListener('click',e=>{if(e.target===d){const r=d.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)done(null);}});
 build(d,done);d.showModal();d.querySelector('button')?.focus();
});
const stackedDialog=openDialog;
const drawSendButton=()=>{};
function toast(text){$('fixtureNote').textContent=text;}
const t=()=>Math.floor(Date.now()/1000);
const rows=[
 {n:2,key:'demo-2',five_hour:100,week:74,signal:true,ready:true,status:'ok',available:true,left:74,blocked:false,resets:{five_hour:t()+3600,week:t()+188000}},
 {n:1,key:'demo-1',five_hour:84,week:42,signal:true,ready:true,status:'ok',available:true,left:42,blocked:false,resets:{five_hour:t()+8900,week:t()+218000}},
 {n:3,key:'demo-3',five_hour:47,week:18,signal:true,ready:true,status:'ok',available:true,left:18,blocked:false,resets:{five_hour:t()+16000,week:t()+240000}},
 {n:4,key:'demo-4',five_hour:2,week:61,signal:true,ready:false,status:'ok',available:true,left:2,blocked:false,reserve_low:true,waiting_for:['five_hour'],resets:{five_hour:t()+820,week:t()+260000}},
 {n:5,key:'demo-5',five_hour:null,week:null,signal:false,ready:false,status:'unlinked',available:true,left:null,blocked:false},
 {n:6,key:'demo-6',five_hour:65,week:74,signal:true,ready:false,status:'disabled',available:false,left:65,blocked:true,resets:{}},
];
const defaults={mode:'off',source:'global',interval:5,priority:'auto',local:2,current:null,supported:true,version:null};
const defaultOrder=rows.filter(r=>r.available).map(r=>({n:r.n,key:r.key,unknown:!r.signal}));
let settings={...defaults},sequence=0;
const view={session:'preview',state:{id:'preview',fh_auto:{...settings}}};
const changed=()=>{view.state.fh_auto={...settings};window.dispatchEvent(new Event('freehand-state'));};
async function api(url,body){
 if(url!=='/api/sessions/preview/fh-auto')throw Error('Preview only');
 if(body.action==='get')return {...settings,rows:rows.map(r=>({...r,selected:!!settings.order?.some(x=>x.n===r.n),unknown:!r.signal}))};
 if(body.version!==settings.version)throw Error('Настройки изменились');
 if(body.action==='inherit'){
   settings={...defaults,version:'fixture-'+(++sequence),order:defaultOrder,primary:defaultOrder[0]?.n};
 }else if(body.action==='save'){
   if(body.mode==='off'){
     settings={...settings,source:'chat',mode:'off',current:null,version:'fixture-'+(++sequence)};
   }else{
     const order=[body.primary,...body.order];
     const current=order.find(e=>rows.some(r=>r.n===e.n&&r.ready))?.n||null;
     settings={...defaults,source:'chat',mode:'auto',version:'fixture-'+(++sequence),current,primary:current||body.primary?.n,interval:body.interval,priority:body.priority,order};
   }
 }else if(body.action==='check_now')settings.manual_until=t()+60;
 else throw Error('Preview only');
 return {...settings};
}
"""
header = """<!doctype html>
<html lang="ru" data-theme="dark">
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:;">
<title>Freehand · интерактивный предпросмотр Auto</title>
<!-- Base styles: Microsoft Freehand 0.1.5, upstream https://github.com/microsoft/FreeHand (MIT). -->
<style>"""
fixture_css = r"""
body{display:flex!important;justify-content:center;align-items:center;min-height:100dvh;padding:20px;background:var(--bg)}
.fixture{width:min(680px,100%);margin:auto}
.fixture header{display:flex;justify-content:space-between;align-items:center;margin-bottom:40px}
.fixture header b{font-size:16px}
.fixture-note{font-size:12px;color:var(--muted);line-height:1.5}
.fixture h1{font-size:28px;font-weight:600;letter-spacing:-.02em;text-align:center;margin:70px 0 20px}
.fixture #composer{position:relative!important;display:block!important;width:100%!important;margin:0 auto;padding:14px;border-radius:24px;border:1px solid var(--hair);background:var(--raised);box-shadow:var(--shadow);max-width:100%}
.fixture #composer textarea{width:100%;min-height:80px;resize:none;background:none;border:none;color:var(--ink);outline:none;font:inherit;padding:10px}
.fixture #composer .bar{display:flex;align-items:center;gap:8px;justify-content:flex-start}
.fixture .theme,.fixture .btn{font:inherit;padding:7px 12px;border-radius:10px;border:1px solid var(--hair)}
.fixture #fixtureNote{min-height:20px;text-align:center;margin-top:24px}
"""
body = r"""
</style><body><main class="fixture">
<header><b>Freehand Studio</b><button class="theme" id="theme">Сменить тему</button></header>
<div class="fixture-note">ИНТЕРАКТИВНЫЙ ПРЕДПРОСМОТР · ДЕМО-ДАННЫЕ<br>Реальные JS/CSS компонента Auto, локальный тестовый адаптер. Без входа, отправки контекста и запросов к API.</div>
<h1>С чего начнём?</h1>
<div id="composer"><textarea aria-label="Сообщение" placeholder="Сообщение Freehand" readonly></textarea>
<div class="bar"><button class="chip" id="model" type="button">Модель · High</button><button class="chip" id="send" disabled>↑</button></div></div>
<div id="fixtureNote" class="fixture-note">Нажмите «Авто», чтобы проверить настройки.</div>
</main><script>"""
end = r"""
$('theme').onclick=()=>document.documentElement.dataset.theme=document.documentElement.dataset.theme==='dark'?'light':'dark';
changed();
$('fh-auto').click();
</script></body></html>"""
# Escape raw closing script tags defensively (the source is trusted project code).
source = adapter + "\nfunction fhButton(" + button + "\n" + component
assert "</script" not in source.lower()
out = root / "docs/auto-preview.html"
out.write_text("<!-- Licenses: Microsoft Freehand and Freehand Multiaccount\n" + licenses + "\n-->\n" + header + styles + fixture_css + body + source + end, encoding="utf-8")
print(out.name, out.stat().st_size)
