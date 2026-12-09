"""Web demo: pick a call, extract deal intelligence, sync to CRM + Slack."""
import logging

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from app import config
from app.loader import FileLoader
from app.ratelimit import RateLimited, check, client_id_from
from app.runner import process_call, process_thread
from app.thread import build_threads


def _gate(request: Request, secret: str) -> None:
    """Auth plus rate limiting -- every call here spends Claude tokens."""
    if config.WEBHOOK_SECRET and secret != config.WEBHOOK_SECRET:
        raise HTTPException(status_code=401, detail="invalid access key")
    try:
        check(client_id_from(request))
    except RateLimited as limited:
        raise HTTPException(status_code=429, detail=str(limited),
                            headers={"Retry-After": str(limited.retry_after)})

def _prefers_html(request: Request) -> bool:
    """Browser navigation asks for text/html. API clients stay on JSON."""
    accept = request.headers.get("accept", "")
    for part in accept.split(","):
        media = part.split(";", 1)[0].strip().lower()
        if media == "text/html":
            return True
        if media == "application/json":
            return False
    return False


logging.basicConfig(level=logging.INFO)
_docs_on = config.ENABLE_API_DOCS
app = FastAPI(
    title="call-intel",
    version="1.0.0",
    docs_url="/docs" if _docs_on else None,
    redoc_url="/redoc" if _docs_on else None,
    openapi_url="/openapi.json" if _docs_on else None,
)


@app.get("/health")
def health():
    return {"status": "ok", "mock": config.MOCK}


@app.get("/calls")
def calls():
    return FileLoader().list_calls()


@app.get("/threads")
def threads():
    return build_threads(FileLoader().list_calls())


@app.get("/transcript/{call_id}")
def transcript(call_id: str):
    """Raw transcript, so a demo can show the source next to the extraction."""
    try:
        call = FileLoader().get(call_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"unknown call {call_id}")
    return {"call_id": call_id, "company": call.company, "stage": call.stage,
            "title": call.title, "transcript": call.transcript}


@app.post("/process")
def process(payload: dict, request: Request,
            x_webhook_secret: str = Header(default="")):
    _gate(request, x_webhook_secret)
    call_id = payload.get("call_id", "")
    if not call_id:
        raise HTTPException(status_code=422, detail="call_id required")
    return process_call(call_id, writeback=bool(payload.get("writeback", True)))


@app.post("/process-thread")
def process_thread_endpoint(payload: dict, request: Request,
                            x_webhook_secret: str = Header(default="")):
    _gate(request, x_webhook_secret)
    thread_id = payload.get("thread", "")
    try:
        return process_thread(thread_id, writeback=bool(payload.get("writeback", True)))
    except KeyError:
        raise HTTPException(status_code=404, detail=f"unknown thread {thread_id}")


PAGE = """<!doctype html>
<html><head><title>Call Intel — live demo on demo data</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 :root{--ink:#16232e;--mut:#5c6b78;--line:#dde4ea;--brand:#1f4e5f;--bad:#b3392e;--ok:#1a7f4e}
 *{box-sizing:border-box}
 body{font-family:system-ui,sans-serif;background:#f2f5f7;color:var(--ink);margin:0;
      padding:2.5rem 1rem;display:flex;flex-direction:column;align-items:center;gap:1.25rem}
 .card{background:#fff;border:1px solid var(--line);border-radius:12px;
       box-shadow:0 2px 10px rgba(22,35,46,.06);padding:1.75rem;width:100%;max-width:880px}
 h1{font-size:1.25rem;margin:0 0 .25rem}
 .sub{color:var(--mut);font-size:.85rem;margin:0 0 1rem;line-height:1.5}
 button{padding:.5rem .9rem;border:0;border-radius:8px;background:var(--brand);color:#fff;
        font:inherit;font-weight:600;cursor:pointer;font-size:.82rem}
 button:disabled{opacity:.5;cursor:wait}
 button.ghost{background:#eaf1f4;color:var(--brand)}

 /* accordion: each call opens to reveal the raw transcript.
    Flex lives on an inner span, not on summary itself: display:flex on
    summary drops its button role, and a flex gap is not a text space, so
    "Fernworks" + "discovery" never read as "Fernworks discovery". */
 .acc{border:1px solid var(--line);border-radius:10px;margin:.5rem 0;overflow:hidden}
 .acc>summary{list-style:none;cursor:pointer;background:#fbfcfd}
 .acc>summary::-webkit-details-marker{display:none}
 .acc>summary::marker{content:none}
 .acc .sum{display:flex;align-items:center;gap:.6rem;padding:.8rem 1rem}
 .acc[open]>summary{border-bottom:1px solid var(--line)}
 .caret{color:var(--mut);font-size:.8rem;transition:transform .15s}
 .acc[open] .caret{transform:rotate(90deg)}
 .acc .who{font-weight:600;font-size:.92rem}
 .acc .meta{color:var(--mut);font-size:.78rem;margin-left:auto;text-align:right}
 .body{padding:1rem}
 .transcript{background:#f7f9fa;border:1px solid var(--line);border-radius:8px;
             padding:.9rem 1rem;max-height:300px;overflow:auto;white-space:pre-wrap;
             font-size:.82rem;line-height:1.55;color:#26333f}
 .actions{display:flex;gap:.6rem;align-items:center;margin-top:.75rem}
 .hint{color:var(--mut);font-size:.78rem}

 .grid{display:grid;grid-template-columns:1fr 1fr;gap:.6rem;margin:.75rem 0}
 .m{border:1px solid var(--line);border-radius:8px;padding:.6rem .7rem}
 .m b{display:block;font-size:.72rem;text-transform:uppercase;letter-spacing:.04em;color:var(--mut)}
 .m .v{font-size:.85rem;margin:.2rem 0}
 .m .q{font-size:.75rem;color:var(--mut);font-style:italic}
 .bar{height:4px;background:#eef2f4;border-radius:2px;margin-top:.35rem}
 .bar i{display:block;height:4px;border-radius:2px;background:var(--brand)}
 .chip{display:inline-block;background:#eaf1f4;color:var(--brand);border-radius:99px;
       padding:.15rem .6rem;font-size:.75rem;font-weight:600;margin:0 .3rem .3rem 0}
 .chip.ok{background:#e7f5ed;color:var(--ok)}
 .out{border-top:2px solid var(--brand);margin-top:1rem;padding-top:.9rem}
 .err{color:var(--bad);font-weight:600}
 ul{margin:.4rem 0;padding-left:1.1rem}li{font-size:.85rem;margin:.25rem 0}
 table{width:100%;border-collapse:collapse}
 td,th{padding:.55rem .5rem;border-bottom:1px solid var(--line);text-align:left;font-size:.88rem}
 th{color:var(--mut);font-size:.72rem;text-transform:uppercase;letter-spacing:.04em}
 @media(max-width:640px){.grid{grid-template-columns:1fr}}

 .stack{margin-top:.2rem}
 .stack h2{font-size:.95rem;margin:0 0 .15rem}
 .stack .grp{display:flex;flex-wrap:wrap;gap:.35rem;align-items:center;margin:.55rem 0}
 .stack .lbl{font-size:.7rem;text-transform:uppercase;letter-spacing:.05em;
             color:var(--mut);min-width:96px}
 .tag{display:inline-block;border-radius:6px;padding:.2rem .55rem;font-size:.75rem;
      font-weight:600;border:1px solid var(--line);background:#fbfcfd;color:var(--ink)}
 .tag.api{background:#eaf1f4;border-color:#cfe0e6;color:var(--brand)}
 .tag.ai{background:#f3ecfa;border-color:#e0d0f0;color:#5b3d8a}
 .tag.py{background:#eef5ee;border-color:#d3e6d3;color:#2c6b3f}
 .stack .note{font-size:.78rem;color:var(--mut);margin:.7rem 0 0;line-height:1.5}
 .stack a{color:var(--brand)}

 .outcome{width:100%;max-width:880px;margin:0;font-size:1.05rem;font-weight:600;
          line-height:1.45}
 .keycard{display:flex;flex-wrap:wrap;align-items:center;gap:.65rem .75rem}
 .keycard input{flex:1 1 12rem;min-width:0;padding:.5rem .7rem;border:1px solid var(--line);
                border-radius:8px;font:inherit;font-size:.88rem;color:var(--ink);background:#fff}
 .state{font-size:.75rem;font-weight:700;border-radius:99px;padding:.25rem .6rem;
        border:1px solid transparent}
 .state.locked{background:#fff6e5;color:#6b4e00;border-color:#f0c775}
 .state.unlocked{background:#e7f5ed;color:var(--ok);border-color:#b7e4c7}
 .keycard a,.err a{color:var(--brand)}
 .keycard.attention{border-color:#e0b15a;box-shadow:0 0 0 3px rgba(240,199,117,.5)}
</style></head><body>
<p class="outcome">Turns sales-call transcripts into evidence-backed MEDDPICC in the CRM: on this demo's 9 calls across 6 accounts, substantive calls fill 8/8 elements with a verbatim quote, and BrightLoop moves from 4/8 to 7/8.</p>
<div class="card keycard" id="keycard" data-state="locked">
 <span class="state locked" id="keystate">Locked</span>
 <input id="keyfield" type="password" autocomplete="off" spellcheck="false"
        placeholder="Demo access key" aria-label="Demo access key">
 <button type="button" id="keysave">Save</button>
 <span class="hint">No key? Request access: <a href="mailto:surajsantlaniwork@gmail.com">surajsantlaniwork@gmail.com</a></span>
</div>
<div class="card">
 <h1>Call Intelligence</h1>
 <p class="sub">Open a call to read the transcript, then extract it. The
 pipeline pulls MEDDPICC with a <b>verbatim quote and confidence for every element</b>,
 plus budget, timeline, competitors, objections and next steps, writes it to the CRM deal
 and posts a Slack digest.<br>
 This is a live demo instance on synthetic transcripts and demo data, calling the real
 extraction, HubSpot, and Slack APIs. Fixtures are Gong-shaped (all companies invented)
 so extraction quality can be tested against known signals; a Gong loader would use the same interface.</p>
 <div id="calls"></div>
</div>

<div class="card">
 <h1>Deal threads</h1>
 <p class="sub">Three accounts have a follow-up call. Processing a thread diffs each call
 against the previous one, so you see the deal <b>maturing</b> — which MEDDPICC gaps closed,
 which objections were resolved, which competitors appeared or dropped out.</p>
 <table id="th"><tr><th>Account</th><th>Calls</th><th></th></tr></table>
</div>
<div class="card" id="threadout" style="display:none"></div>

<div class="card stack">
 <h2>Built with</h2>
 <div class="grp"><span class="lbl">Runtime</span><span class="tag py">Python 3.12</span><span class="tag py">FastAPI</span><span class="tag py">Vercel serverless</span></div><div class="grp"><span class="lbl">LLM</span><span class="tag ai">Claude API (Messages)</span><span class="tag ai">claude-haiku-4-5</span></div><div class="grp"><span class="lbl">Validation</span><span class="tag py">pydantic schema</span><span class="tag py">retry with error fed back</span></div><div class="grp"><span class="lbl">CRM</span><span class="tag api">HubSpot deals</span><span class="tag api">associations</span><span class="tag api">logged call activities</span></div><div class="grp"><span class="lbl">Messaging</span><span class="tag api">Slack Block Kit</span></div>
 <p class="note">About $0.01 per call on Haiku; mock mode replays committed extractions so tests cost nothing &middot;
 <a href="https://github.com/rudegoat/call-intel" target="_blank" rel="noopener">Source on GitHub</a></p>
</div>

<script>
/* Access key handling.
   Accept ?key=... once, remember it in localStorage, then strip it from the
   URL so a live access key never sits in the address bar during a screen
   share. The field above saves the same localStorage entry. */
const KEY_STORE='gtm_demo_key';
(function(){
  const p=new URLSearchParams(location.search).get('key');
  if(p&&p.trim()){localStorage.setItem(KEY_STORE,p.trim());history.replaceState({},'',location.pathname);}
})();
function demoKey(){return (localStorage.getItem(KEY_STORE)||'').trim();}
function renderKeyState(){
  const on=!!demoKey();
  const state=document.getElementById('keystate');
  const card=document.getElementById('keycard');
  state.textContent=on?'Unlocked':'Locked';
  state.className='state '+(on?'unlocked':'locked');
  card.dataset.state=on?'unlocked':'locked';
}
function saveKey(){
  const input=document.getElementById('keyfield');
  const value=input.value.trim();
  if(!value){input.focus();return;}
  localStorage.setItem(KEY_STORE,value);
  input.value='';
  input.placeholder='Saved in this browser';
  document.getElementById('keycard').classList.remove('attention');
  renderKeyState();
}
document.getElementById('keysave').addEventListener('click',saveKey);
document.getElementById('keyfield').addEventListener('keydown',function(e){
  if(e.key==='Enter'){e.preventDefault();saveKey();}
});
if(demoKey()) document.getElementById('keyfield').placeholder='Saved in this browser';
renderKeyState();
function authRejected(){
  const card=document.getElementById('keycard');
  if(card) card.classList.add('attention');
  return '<p class="err">That access key was not accepted. Enter it in the '+
    '<a href="#keycard">access key field at the top</a> and press Save, then try again.</p>';
}

const esc=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;');

function meddCard(name,ev){
 return '<div class="m"><b>'+name.replace(/_/g,' ')+'</b>'+
  (ev.value?'<div class="v">'+esc(ev.value)+'</div>'+
    (ev.quote?'<div class="q">&ldquo;'+esc(ev.quote)+'&rdquo;</div>':'')+
    '<div class="bar"><i style="width:'+Math.round(ev.confidence*100)+'%"></i></div>'
   :'<div class="q">not covered on this call</div>')+'</div>';
}

async function loadCalls(){
 const calls=await (await fetch('/calls')).json();
 const host=document.getElementById('calls');
 for(const c of calls){
  const d=document.createElement('details');
  d.className='acc';
  d.innerHTML=
   '<summary><span class="sum">'+
   '<span class="caret">&#9654;</span> '+
   '<span class="who">'+esc(c.company)+'</span> '+
   '<span class="chip">'+esc(c.stage)+'</span> '+
   '<span class="meta">'+esc(c.title)+'</span>'+
   '</span></summary>'+
   '<div class="body">'+
     '<div class="transcript" id="t-'+c.call_id+'">loading transcript…</div>'+
     '<div class="actions">'+
       '<button onclick="extract(\\''+c.call_id+'\\',this)">Extract &amp; sync to CRM</button>'+
       '<span class="hint">runs the LLM extraction, writes the deal, posts to Slack</span>'+
     '</div>'+
     '<div id="o-'+c.call_id+'"></div>'+
   '</div>';
  d.addEventListener('toggle',async()=>{
    if(!d.open) return;
    const pane=document.getElementById('t-'+c.call_id);
    if(pane.dataset.loaded) return;
    try{
      const res=await fetch('/transcript/'+encodeURIComponent(c.call_id));
      if(!res.ok) throw new Error('transcript');
      const t=await res.json();
      pane.textContent=t.transcript||'';
      pane.dataset.loaded='1';
    }catch(err){
      pane.textContent='Could not load this transcript. Close the call and open it again.';
    }
  });
  host.appendChild(d);
 }
}

async function extract(id,btn){
 const out=document.getElementById('o-'+id);
 btn.disabled=true;btn.textContent='Extracting…';
 out.innerHTML='<div class="out"><p class="sub">Running schema-enforced extraction, '+
   'writing the deal, posting the digest…</p></div>';
 try{
  const res=await fetch('/process',{method:'POST',
    headers:{'Content-Type':'application/json','X-Webhook-Secret':demoKey()},
    body:JSON.stringify({call_id:id})});
  const d=await res.json();
  if(!res.ok){
    out.innerHTML='<div class="out">'+(res.status===401
      ?authRejected():'<p class="err">'+esc(JSON.stringify(d.detail))+'</p>')+'</div>';
  }else{
    const e=d.extraction;
    const conf=Object.keys(e.meddpicc).filter(k=>e.meddpicc[k].value&&
      e.meddpicc[k].confidence>=0.8).length;
    const money=e.deal_value&&e.deal_value.amount
      ?'<span class="chip ok">$'+Number(e.deal_value.amount).toLocaleString()+'</span>':'';
    const when=e.timeline&&e.timeline.expected_close_date
      ?'<span class="chip">closes '+esc(e.timeline.expected_close_date)+'</span>':'';
    out.innerHTML='<div class="out">'+
      '<h1>'+esc(e.company)+' <span class="chip">'+esc(e.call_stage)+'</span>'+
      '<span class="chip">'+esc(e.sentiment)+'</span>'+
      '<span class="chip ok">MEDDPICC '+conf+'/8</span>'+money+when+'</h1>'+
      '<p class="sub">'+esc(e.summary)+'</p>'+
      (e.competitors_mentioned.length
        ?'<div>'+e.competitors_mentioned.map(c=>'<span class="chip">vs '+esc(c)+'</span>').join('')+'</div>':'')+
      '<div class="grid">'+Object.entries(e.meddpicc).map(([k,v])=>meddCard(k,v)).join('')+'</div>'+
      '<b>Next steps</b><ul>'+e.next_steps.map(s=>'<li>'+esc(s.step)+
        ' — <b>'+esc(s.owner||'unowned')+'</b></li>').join('')+'</ul>'+
      (e.risks.length?'<b>Risks</b><ul>'+e.risks.map(r=>'<li>'+esc(r)+'</li>').join('')+'</ul>':'')+
      '<p class="hint">Deal '+(d.deal_created?'created':'updated')+': '+esc(d.deal_id)+
      ' · call logged as a CRM activity · Slack digest sent.</p></div>';
  }
 }catch(err){out.innerHTML='<div class="out"><p class="err">'+esc(err)+'</p></div>';}
 btn.disabled=false;btn.textContent='Extract & sync to CRM';
}

async function loadThreads(){
 const threads=await (await fetch('/threads')).json();
 const th=document.getElementById('th');
 for(const id of Object.keys(threads)){
  const cs=threads[id];
  if(cs.length<2) continue;
  const tr=document.createElement('tr');
  tr.innerHTML='<td>'+esc(cs[0].company)+'</td><td>'+cs.map(c=>esc(c.stage)).join(' &rarr; ')+'</td>'+
   '<td><button class="ghost" onclick="goThread(\\''+id+'\\',this)">Process thread</button></td>';
  th.appendChild(tr);
 }
}

async function goThread(id,btn){
 const out=document.getElementById('threadout');
 btn.disabled=true;btn.textContent='Processing…';
 out.style.display='block';
 out.innerHTML='<p class="sub">Extracting every call in the thread and diffing them…</p>';
 try{
  const res=await fetch('/process-thread',{method:'POST',
   headers:{'Content-Type':'application/json','X-Webhook-Secret':demoKey()},
   body:JSON.stringify({thread:id})});
  const d=await res.json();
  if(!res.ok){out.innerHTML=res.status===401
    ?authRejected():'<p class="err">'+esc(JSON.stringify(d.detail))+'</p>';return;}
  let html='<h1>'+esc(d.company)+' — deal timeline</h1>';
  d.calls.forEach(function(c,i){
   const e=c.extraction;
   const conf=Object.keys(e.meddpicc).filter(k=>e.meddpicc[k].value&&
     e.meddpicc[k].confidence>=0.8).length;
   html+='<div class="m" style="margin:.6rem 0"><b>Call '+(i+1)+' &middot; '+esc(e.call_stage)+
    ' <span class="chip">'+esc(e.sentiment)+'</span></b>'+
    '<div class="v">MEDDPICC confirmed '+conf+'/8</div>'+
    (c.delta_headline?'<div class="q">&#8627; '+esc(c.delta_headline)+'</div>':'')+
    (c.delta&&c.delta.newly_covered.length?'<div class="q">newly confirmed: '+
      esc(c.delta.newly_covered.join(', '))+'</div>':'')+
    (c.delta&&c.delta.objections_resolved.length?'<div class="q">resolved: '+
      esc(c.delta.objections_resolved.map(o=>o.slice(0,60)).join('; '))+'</div>':'')+
    (c.delta&&c.delta.objections_new.length?'<div class="q">new objection: '+
      esc(c.delta.objections_new.map(o=>o.slice(0,60)).join('; '))+'</div>':'')+
    (c.delta&&c.delta.competitors_new.length?'<div class="q">new competitor: '+
      esc(c.delta.competitors_new.join(', '))+'</div>':'')+
    '</div>';
  });
  out.innerHTML=html;
 }catch(e){out.innerHTML='<p class="err">'+esc(e)+'</p>';}
 finally{btn.disabled=false;btn.textContent='Process thread';}
}

loadCalls();loadThreads();
</script></body></html>"""



@app.get("/", response_class=HTMLResponse)
def page():
    return PAGE


NOT_FOUND_PAGE = """<!doctype html>
<html><head><title>Page not found — Call Intel</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
 body{font-family:system-ui,sans-serif;background:#f2f5f7;color:#16232e;margin:0;
      padding:2.5rem 1rem;display:flex;justify-content:center}
 .card{background:#fff;border:1px solid #dde4ea;border-radius:12px;
       box-shadow:0 2px 10px rgba(22,35,46,.06);padding:1.75rem;width:100%;max-width:880px}
 h1{font-size:1.25rem;margin:0 0 .25rem}
 .sub{color:#5c6b78;font-size:.85rem;margin:0 0 1rem;line-height:1.5}
 a{color:#1f4e5f;font-weight:600}
</style></head><body>
<div class="card">
 <h1>This page isn't part of the demo</h1>
 <p class="sub">That address doesn't match a page here. The call list, transcripts, and deal threads are on the home page.</p>
 <p><a href="/">Back to Call Intelligence</a></p>
</div>
</body></html>"""


@app.get("/{full_path:path}", include_in_schema=False)
def unknown_page(request: Request, full_path: str):
    """HTML for a browser that typed a bad address; JSON for API clients."""
    if _prefers_html(request):
        return HTMLResponse(NOT_FOUND_PAGE, status_code=404)
    return JSONResponse({"detail": "Not Found"}, status_code=404)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8002)
