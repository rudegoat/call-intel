"""Web demo: pick a call, extract deal intelligence, sync to CRM + Slack."""
import logging

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse

from app import config
from app.loader import FileLoader
from app.runner import process_call

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="call-intel", version="1.0.0")


@app.get("/health")
def health():
    return {"status": "ok", "mock": config.MOCK}


@app.get("/calls")
def calls():
    return FileLoader().list_calls()


@app.post("/process")
def process(payload: dict, x_webhook_secret: str = Header(default="")):
    if config.WEBHOOK_SECRET and x_webhook_secret != config.WEBHOOK_SECRET:
        raise HTTPException(status_code=401, detail="invalid access key")
    call_id = payload.get("call_id", "")
    if not call_id:
        raise HTTPException(status_code=422, detail="call_id required")
    return process_call(call_id, writeback=bool(payload.get("writeback", True)))


PAGE = """<!doctype html>
<html><head><title>Call Intel — live demo</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 :root{--ink:#16232e;--mut:#5c6b78;--line:#dde4ea;--brand:#1f4e5f;--bad:#b3392e;--ok:#1a7f4e}
 *{box-sizing:border-box}
 body{font-family:system-ui,sans-serif;background:#f2f5f7;color:var(--ink);margin:0;
      padding:2.5rem 1rem;display:flex;flex-direction:column;align-items:center;gap:1.25rem}
 .card{background:#fff;border:1px solid var(--line);border-radius:12px;
       box-shadow:0 2px 10px rgba(22,35,46,.06);padding:1.75rem;width:100%;max-width:820px}
 h1{font-size:1.25rem;margin:0 0 .25rem}
 .sub{color:var(--mut);font-size:.85rem;margin:0 0 1rem}
 table{width:100%;border-collapse:collapse}
 td,th{padding:.6rem .5rem;border-bottom:1px solid var(--line);text-align:left;font-size:.9rem}
 th{color:var(--mut);font-size:.75rem;text-transform:uppercase;letter-spacing:.04em}
 button{padding:.5rem .9rem;border:0;border-radius:8px;background:var(--brand);color:#fff;
        font:inherit;font-weight:600;cursor:pointer;font-size:.82rem}
 button:disabled{opacity:.5;cursor:wait}
 .grid{display:grid;grid-template-columns:1fr 1fr;gap:.6rem;margin:.75rem 0}
 .m{border:1px solid var(--line);border-radius:8px;padding:.6rem .7rem}
 .m b{display:block;font-size:.72rem;text-transform:uppercase;letter-spacing:.04em;color:var(--mut)}
 .m .v{font-size:.85rem;margin:.2rem 0}
 .m .q{font-size:.75rem;color:var(--mut);font-style:italic}
 .bar{height:4px;background:#eef2f4;border-radius:2px;margin-top:.35rem}
 .bar i{display:block;height:4px;border-radius:2px;background:var(--brand)}
 .chip{display:inline-block;background:#eaf1f4;color:var(--brand);border-radius:99px;
       padding:.15rem .6rem;font-size:.75rem;font-weight:600;margin:0 .3rem .3rem 0}
 .err{color:var(--bad);font-weight:600}
 ul{margin:.4rem 0;padding-left:1.1rem}li{font-size:.85rem;margin:.25rem 0}
 @media(max-width:640px){.grid{grid-template-columns:1fr}}
</style></head><body>
<div class="card">
 <h1>Call Intelligence</h1>
 <p class="sub">Sales call transcripts → structured MEDDPICC with verbatim evidence and
 confidence → written to the CRM deal + Slack digest. Transcripts below are Gong-shaped
 synthetic fixtures (all companies invented); in production a Gong loader plugs into the same interface.</p>
 <table id="t"><tr><th>Call</th><th>Company</th><th>Stage</th><th></th></tr></table>
</div>
<div class="card" id="result" style="display:none"></div>
<script>
const out=document.getElementById('result');
async function load(){
 const calls=await (await fetch('/calls')).json();
 const t=document.getElementById('t');
 for(const c of calls){
  const tr=document.createElement('tr');
  tr.innerHTML='<td>'+c.title+'</td><td>'+c.company+'</td><td>'+c.stage+'</td>'+
   '<td><button onclick="go(\\''+c.call_id+'\\',this)">Extract & sync</button></td>';
  t.appendChild(tr);
 }
}
function meddCard(name,ev){
 return '<div class="m"><b>'+name.replace(/_/g,' ')+'</b>'+
  (ev.value?'<div class="v">'+ev.value+'</div>'+(ev.quote?'<div class="q">&ldquo;'+ev.quote+'&rdquo;</div>':'')+
   '<div class="bar"><i style="width:'+Math.round(ev.confidence*100)+'%"></i></div>'
   :'<div class="q">not covered yet</div>')+'</div>';
}
async function go(id,btn){
 btn.disabled=true;btn.textContent='Extracting…';
 out.style.display='block';
 out.innerHTML='<p class="sub">Running LLM extraction with schema enforcement, syncing deal…</p>';
 try{
  const key=new URLSearchParams(location.search).get('key')||'';
  const res=await fetch('/process',{method:'POST',
   headers:{'Content-Type':'application/json','X-Webhook-Secret':key},
   body:JSON.stringify({call_id:id})});
  const d=await res.json();
  if(!res.ok){out.innerHTML='<p class="err">'+(res.status===401?'Access key missing or invalid.':JSON.stringify(d.detail))+'</p>';}
  else{
   const e=d.extraction;
   const medd=Object.entries(e.meddpicc).map(([k,v])=>meddCard(k,v)).join('');
   out.innerHTML='<h1>'+e.company+' — '+e.call_stage+' <span class="chip">'+e.sentiment+'</span></h1>'+
    '<p class="sub">'+e.summary+'</p>'+
    (e.competitors_mentioned.length?'<div>'+e.competitors_mentioned.map(c=>'<span class="chip">vs '+c+'</span>').join('')+'</div>':'')+
    '<div class="grid">'+medd+'</div>'+
    '<b>Next steps</b><ul>'+e.next_steps.map(s=>'<li>'+s.step+' — <b>'+(s.owner||'unowned')+'</b></li>').join('')+'</ul>'+
    (e.risks.length?'<b>Risks</b><ul>'+e.risks.map(r=>'<li>'+r+'</li>').join('')+'</ul>':'')+
    '<p class="sub">Deal '+(d.deal_created?'created':'updated')+': '+d.deal_id+' — Slack digest sent.</p>';
  }
 }catch(err){out.innerHTML='<p class="err">'+err+'</p>';}
 btn.disabled=false;btn.textContent='Extract & sync';
}
load();
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def page():
    return PAGE


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8002)
