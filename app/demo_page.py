"""Marketing page and the saved-sample bundle the page renders.

Numbers on the page are computed from the committed fixtures. The sample
tab does not call a model or a CRM.
"""
import json
from html import escape

from app import config
from app.loader import FileLoader
from app.schema import CallExtraction
from app.thread import build_threads, coverage, diff

PROVENANCE = (
    "Saved sample output from the synthetic corpus. "
    "Companies, people, and figures are fictional. "
    "This is not a live model call and not a fact about a real company."
)


def build_bundle() -> dict:
    loader = FileLoader()
    calls = loader.list_calls()
    saved = []
    by_id: dict[str, CallExtraction] = {}
    for meta in calls:
        raw = (config.EXTRACTIONS_DIR / f"{meta['call_id']}.json").read_text(encoding="utf-8")
        extraction = CallExtraction.model_validate_json(raw)
        confirmed, mentioned = coverage(extraction)
        by_id[meta["call_id"]] = extraction
        saved.append({
            **meta,
            "confirmed": confirmed,
            "mentioned": mentioned,
            "extraction": extraction.model_dump(),
        })

    threads_out = []
    best = None
    for thread_id, group in build_threads(calls).items():
        if len(group) < 2:
            continue
        steps = []
        previous = None
        for meta in group:
            extraction = by_id[meta["call_id"]]
            confirmed, _mentioned = coverage(extraction)
            delta = diff(previous, extraction) if previous is not None else None
            steps.append({
                "call_id": meta["call_id"],
                "stage": extraction.call_stage,
                "confirmed": confirmed,
                "delta_headline": delta.headline() if delta else "",
                "newly_covered": delta.newly_covered if delta else [],
            })
            if delta is not None:
                gain = delta.coverage_after - delta.coverage_before
                if best is None or gain > best["gain"]:
                    best = {
                        "company": extraction.company,
                        "before": delta.coverage_before,
                        "after": delta.coverage_after,
                        "newly": list(delta.newly_covered),
                        "gain": gain,
                    }
            previous = extraction
        threads_out.append({
            "thread": thread_id,
            "company": group[0]["company"],
            "calls": steps,
        })

    companies = {row["company"] for row in saved}
    if best and "Economic Buyer" in best["newly"]:
        caption = f"{best['company']}. Economic buyer confirmed on the follow-up."
    elif best and best["newly"]:
        caption = f"{best['company']}. {best['newly'][0]} confirmed on the follow-up."
    elif best:
        caption = f"{best['company']} follow-up."
    else:
        caption = "No follow-up has moved confirmed coverage."

    metrics = {
        "calls": len(saved),
        "accounts": len(companies),
        "threads": len(threads_out),
        "full_coverage_calls": sum(1 for row in saved if row["confirmed"] == 8),
        "progression_company": best["company"] if best else "",
        "coverage_before": best["before"] if best else 0,
        "coverage_after": best["after"] if best else 0,
        "progression_caption": caption,
    }
    return {
        "provenance": PROVENANCE,
        "metrics": metrics,
        "calls": saved,
        "threads": threads_out,
    }


def render_page() -> str:
    bundle = build_bundle()
    metrics = bundle["metrics"]
    payload = json.dumps(bundle, ensure_ascii=False).replace("<", "\\u003c")
    html = PAGE
    replacements = {
        "@@CALLS@@": str(metrics["calls"]),
        "@@ACCOUNTS@@": str(metrics["accounts"]),
        "@@THREADS@@": str(metrics["threads"]),
        "@@FULL@@": str(metrics["full_coverage_calls"]),
        "@@BEFORE@@": str(metrics["coverage_before"]),
        "@@AFTER@@": str(metrics["coverage_after"]),
        "@@COMPANY@@": escape(metrics["progression_company"]),
        "@@CAPTION@@": escape(metrics["progression_caption"]),
        "@@DATA@@": payload,
    }
    for token, value in replacements.items():
        html = html.replace(token, value)
    return html


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Call Intel — sales call extraction</title>
<meta name="description" content="Turn a sales call into evidence-backed MEDDPICC. Sample results from a synthetic corpus, or a rate-limited live run.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 20 20'%3E%3Crect width='20' height='20' rx='5' fill='%234F46E5'/%3E%3Cpath d='M5 7h10M5 10h7M5 13h10' stroke='%23fff' stroke-width='1.4' stroke-linecap='round'/%3E%3C/svg%3E">
<style>
:root {
  --bg: #FAFAFA;
  --surface: #FFFFFF;
  --border: #E5E7EB;
  --text: #0A0A0A;
  --muted: #6B7280;
  --accent: #4F46E5;
  --accent-ink: #3730A3;
  --shadow: 0 1px 2px rgba(10,10,10,.04), 0 8px 24px rgba(10,10,10,.04);
  --mono: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  --sans: Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: var(--sans);
  font-size: 16px;
  line-height: 1.5;
}
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
a { color: var(--accent-ink); }
.skip {
  position: absolute; left: 16px; top: -40px; background: var(--surface);
  padding: 8px 12px; border-radius: 8px; z-index: 40;
}
.skip:focus { top: 8px; }
.wrap { max-width: 1120px; margin: 0 auto; padding: 0 24px; }
.topbar {
  position: sticky; top: 0; z-index: 20;
  background: rgba(255,255,255,.92);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--border);
}
.topbar-inner { display: flex; align-items: center; justify-content: space-between; gap: 12px 16px; min-height: 56px; flex-wrap: wrap; }
.brand { display: flex; align-items: center; gap: 8px; color: var(--text); text-decoration: none; font-weight: 600; white-space: nowrap; flex-shrink: 0; }
.nav { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }
.nav a.quiet { color: var(--text); text-decoration: none; font-size: 14px; font-weight: 500; padding: 8px 10px; border-radius: 8px; }
.nav a.quiet:hover { background: #F3F4F6; }
.btn {
  display: inline-flex; align-items: center; justify-content: center;
  background: var(--accent); color: #fff; border: 1px solid transparent;
  border-radius: 8px; padding: 8px 14px; font: inherit; font-size: 14px; font-weight: 600;
  text-decoration: none; cursor: pointer;
}
.btn:hover { background: #4338CA; }
.btn:disabled { opacity: .55; cursor: wait; }
.btn.ghost { background: var(--surface); color: var(--text); border-color: var(--border); }
.btn.ghost:hover { background: #F3F4F6; }
.btn.small { padding: 6px 12px; }
main { padding: 40px 0 64px; }
.hero h1 {
  margin: 0;
  font-size: 40px; line-height: 1.15; letter-spacing: -0.03em; font-weight: 600;
  max-width: 18em;
}
.sub { color: var(--muted); font-size: 16px; max-width: 42em; margin: 12px 0 0; }
.metrics { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-top: 32px; }
.metric, .card, .step {
  background: var(--surface); border: 1px solid var(--border); border-radius: 12px; box-shadow: var(--shadow);
}
.metric { padding: 16px 16px 14px; }
.metric .k { color: var(--muted); font-size: 13px; font-weight: 500; }
.metric .v { margin-top: 8px; font-size: 28px; line-height: 1.1; font-weight: 600; letter-spacing: -0.03em; }
.metric .c { margin-top: 6px; color: var(--muted); font-size: 13px; }
section { margin-top: 56px; }
.kicker { margin: 0 0 8px; color: var(--muted); font-size: 12px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase; }
h2 { margin: 0 0 16px; font-size: 24px; letter-spacing: -0.02em; font-weight: 600; }
.pipeline { display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; }
.step { padding: 16px; }
.step .n {
  display: inline-flex; align-items: center; justify-content: center;
  width: 24px; height: 24px; border-radius: 999px; border: 1px solid var(--border);
  font-size: 12px; font-weight: 600; color: var(--muted);
}
.step h3 { margin: 12px 0 4px; font-size: 14px; font-weight: 600; }
.step p { margin: 0; color: var(--muted); font-size: 13px; }
.card { padding: 8px; }
.tabs { display: flex; gap: 4px; padding: 4px; }
.tabs button[role="tab"] {
  flex: 1; border: 0; background: transparent; color: var(--muted);
  font: inherit; font-size: 14px; font-weight: 600; padding: 8px 12px; border-radius: 8px; cursor: pointer;
}
.tabs button[aria-selected="true"] { background: var(--bg); color: var(--text); box-shadow: inset 0 0 0 1px var(--border); }
.panel { padding: 8px 12px 16px; }
.note { color: var(--muted); font-size: 14px; margin: 8px 0 16px; }
.table-scroll { max-height: 380px; overflow: auto; border: 1px solid var(--border); border-radius: 12px; }
table { width: 100%; border-collapse: collapse; min-width: 640px; }
th, td { padding: 10px 12px; text-align: left; font-size: 14px; border-bottom: 1px solid var(--border); vertical-align: middle; }
th {
  position: sticky; top: 0; background: #fff; z-index: 1;
  color: var(--muted); font-size: 12px; font-weight: 600; letter-spacing: .04em; text-transform: uppercase;
  box-shadow: inset 0 -1px 0 var(--border);
}
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
tbody tr:nth-child(even) { background: #FAFAFA; }
tbody tr:hover { background: #F3F4F6; }
tbody tr[aria-selected="true"] { background: #EEF2FF; }
.mono { font-family: var(--mono); font-size: 12px; }
.pill {
  display: inline-flex; align-items: center; border-radius: 999px;
  border: 1px solid var(--border); background: #FAFAFA; color: var(--text);
  padding: 2px 8px; font-size: 12px; font-weight: 500; white-space: nowrap;
}
.pill.accent { background: #EEF2FF; border-color: #E0E7FF; color: var(--accent-ink); }
.detail { margin-top: 16px; border: 1px solid var(--border); border-radius: 12px; padding: 16px; }
.detail h3 { margin: 0; font-size: 18px; letter-spacing: -0.02em; }
.head { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 16px; }
.field { border: 1px solid var(--border); border-radius: 12px; padding: 12px; }
.field .name { color: var(--muted); font-size: 12px; font-weight: 600; letter-spacing: .04em; text-transform: uppercase; }
.field .value { margin-top: 6px; font-size: 14px; }
.field blockquote { margin: 8px 0 0; color: var(--muted); font-size: 13px; border-left: 2px solid var(--border); padding-left: 8px; }
.bar { height: 4px; background: #F3F4F6; border-radius: 999px; margin-top: 8px; }
.bar i { display: block; height: 4px; border-radius: 999px; background: var(--accent); }
.list { margin: 8px 0 0; padding-left: 18px; }
.list li { margin: 4px 0; font-size: 14px; }
.transcript {
  margin-top: 12px; max-height: 280px; overflow: auto; white-space: pre-wrap;
  background: #FAFAFA; border: 1px solid var(--border); border-radius: 12px;
  padding: 12px; font-size: 13px; line-height: 1.55;
}
.keyrow { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 8px 0 16px; }
.keyrow input {
  flex: 1 1 200px; min-width: 0; border: 1px solid var(--border); border-radius: 8px;
  padding: 8px 12px; font: inherit; font-size: 14px; background: #fff; color: var(--text);
}
.state { font-size: 12px; font-weight: 600; border-radius: 999px; padding: 2px 8px; border: 1px solid var(--border); }
.state.locked { background: #F3F4F6; color: var(--muted); }
.state.unlocked { background: #EEF2FF; color: var(--accent-ink); border-color: #E0E7FF; }
.keyrow.attention input { border-color: var(--accent); }
.skel { display: grid; gap: 8px; margin-top: 12px; }
.skel i {
  display: block; height: 12px; border-radius: 6px;
  background: linear-gradient(90deg, #F3F4F6 0%, #E5E7EB 50%, #F3F4F6 100%);
  background-size: 200% 100%; animation: shine 1.2s ease-in-out infinite;
}
.skel i.short { width: 55%; }
@keyframes shine { from { background-position: 100% 0; } to { background-position: -100% 0; } }
.err { color: #991B1B; background: #FEF2F2; border: 1px solid #FECACA; border-radius: 8px; padding: 10px 12px; font-size: 14px; }
.writebox { margin-top: 12px; border: 1px solid var(--border); border-radius: 12px; padding: 12px; background: #FAFAFA; font-size: 14px; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip {
  border: 1px solid var(--border); background: var(--surface); border-radius: 999px;
  padding: 6px 10px; font-size: 13px; font-weight: 500;
}
.video-frame { position: relative; width: 100%; padding-top: 56.25%; background: #0A0A0A; border-radius: 12px; overflow: hidden; border: 1px solid var(--border); }
.video-frame video { position: absolute; inset: 0; width: 100%; height: 100%; }
footer { border-top: 1px solid var(--border); padding: 24px 0 40px; color: var(--muted); font-size: 14px; }
footer .wrap { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
footer a { color: var(--muted); }
@media (max-width: 900px) {
  .metrics { grid-template-columns: 1fr 1fr; }
  .pipeline { grid-template-columns: 1fr; }
  .grid { grid-template-columns: 1fr; }
  .hero h1 { font-size: 30px; }
}
@media (max-width: 640px) {
  .wrap { padding: 0 16px; }
  main { padding-top: 24px; }
  .topbar-inner { padding: 8px 0; }
}
</style>
</head>
<body>
<a class="skip" href="#demo">Skip to the demo</a>
<header class="topbar">
  <div class="wrap topbar-inner">
    <a class="brand" href="/">
      <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
        <rect width="20" height="20" rx="5" fill="#4F46E5"/>
        <path d="M5 7h10M5 10h7M5 13h10" stroke="#fff" stroke-width="1.4" stroke-linecap="round"/>
      </svg>
      Call Intel
    </a>
    <nav class="nav" aria-label="Product">
      <a class="quiet" href="https://github.com/rudegoat/call-intel" target="_blank" rel="noopener">GitHub</a>
      <a class="quiet" href="https://gtm-hub-bice.vercel.app" target="_blank" rel="noopener">All projects</a>
      <a class="btn small" href="mailto:surajsantlaniwork@gmail.com">Request access</a>
    </nav>
  </div>
</header>
<main>
  <div class="wrap">
    <section class="hero" aria-labelledby="outcome">
      <p class="kicker">Sales call intelligence</p>
      <h1 id="outcome">Evidence-backed MEDDPICC from the call, ready for the deal record.</h1>
      <p class="sub">Open saved extractions from @@CALLS@@ synthetic calls, or run the live pipeline with an access key. This is a live demo on synthetic transcripts. The companies and people are fictional.</p>
      <div class="metrics">
        <article class="metric"><div class="k">Sample calls</div><div class="v">@@CALLS@@</div><p class="c">Committed fixtures, not a live customer.</p></article>
        <article class="metric"><div class="k">Fictional accounts</div><div class="v">@@ACCOUNTS@@</div><p class="c">Invented so the demo never describes a real company.</p></article>
        <article class="metric"><div class="k">Multi-call threads</div><div class="v">@@THREADS@@</div><p class="c">Follow-ups diffed against the prior call.</p></article>
        <article class="metric"><div class="k">@@COMPANY@@ confirmed</div><div class="v">@@BEFORE@@/8 → @@AFTER@@/8</div><p class="c">@@CAPTION@@</p></article>
      </div>
    </section>

    <section aria-labelledby="how">
      <p class="kicker">How it works</p>
      <h2 id="how">From transcript to a deal note</h2>
      <div class="pipeline">
        <article class="step"><span class="n">1</span><h3>Load</h3><p>File fixtures shaped like a Gong transcript. A Gong loader can use the same fields.</p></article>
        <article class="step"><span class="n">2</span><h3>Extract</h3><p>Claude returns JSON for MEDDPICC, budget, timeline, objections, and next steps.</p></article>
        <article class="step"><span class="n">3</span><h3>Validate</h3><p>Pydantic checks the shape. A bad response is retried with the error, up to 3 attempts.</p></article>
        <article class="step"><span class="n">4</span><h3>Diff</h3><p>A follow-up is compared with the previous call: coverage, objections, competitors.</p></article>
        <article class="step"><span class="n">5</span><h3>Write back</h3><p>HubSpot deal, associations, and a Slack digest. Off unless ENABLE_WRITES is set.</p></article>
      </div>
    </section>

    <section id="demo" aria-labelledby="demo-title">
      <p class="kicker">Demo</p>
      <h2 id="demo-title">Sample results, or a live run</h2>
      <div class="card">
        <div class="tabs" role="tablist" aria-label="Demo mode">
          <button type="button" role="tab" id="tab-sample" aria-selected="true" aria-controls="panel-sample">Sample results</button>
          <button type="button" role="tab" id="tab-live" aria-selected="false" aria-controls="panel-live" tabindex="-1">Run live</button>
        </div>
        <div id="panel-sample" class="panel" role="tabpanel" aria-labelledby="tab-sample">
          <p class="note">Saved output from an earlier extraction of this corpus. No access key, no model call, and no CRM write. @@FULL@@ of @@CALLS@@ calls confirm all 8 MEDDPICC elements. Confirmed means confidence of at least 0.8.</p>
          <h3 style="margin:0 0 8px;font-size:14px;">Deal threads</h3>
          <div class="table-scroll" style="max-height:none;margin-bottom:16px;">
            <table>
              <thead><tr><th>Account</th><th>Path</th><th class="num">Confirmed</th><th>What changed</th></tr></thead>
              <tbody id="thread-body"></tbody>
            </table>
          </div>
          <h3 style="margin:0 0 8px;font-size:14px;">Calls</h3>
          <div class="table-scroll">
            <table>
              <thead><tr><th>Call</th><th>Account</th><th>Stage</th><th>Sentiment</th><th class="num">Confirmed</th><th></th></tr></thead>
              <tbody id="sample-body"></tbody>
            </table>
          </div>
          <div id="sample-detail" class="detail" aria-live="polite"></div>
        </div>
        <div id="panel-live" class="panel" role="tabpanel" aria-labelledby="tab-live" hidden>
          <p class="note" id="write-state">HubSpot and Slack writes are off on this server unless ENABLE_WRITES is set. A live run still extracts and shows what it would write.</p>
          <div class="keyrow" id="keycard">
            <span class="state locked" id="keystate">Locked</span>
            <input id="keyfield" type="password" autocomplete="off" spellcheck="false" placeholder="Demo access key" aria-label="Demo access key">
            <button type="button" class="btn" id="keysave">Save</button>
            <span class="note" style="margin:0;">No key? Request access: <a href="mailto:surajsantlaniwork@gmail.com">surajsantlaniwork@gmail.com</a></span>
          </div>
          <div class="table-scroll">
            <table>
              <thead><tr><th>Call</th><th>Account</th><th>Stage</th><th class="num">Saved coverage</th><th></th></tr></thead>
              <tbody id="live-body"></tbody>
            </table>
          </div>
          <h3 style="margin:16px 0 8px;font-size:14px;">Threads</h3>
          <div class="table-scroll" style="max-height:none;">
            <table>
              <thead><tr><th>Thread</th><th>Account</th><th>Calls</th><th></th></tr></thead>
              <tbody id="live-threads"></tbody>
            </table>
          </div>
          <div id="live-detail" class="detail" aria-live="polite" hidden></div>
        </div>
      </div>
    </section>

    <section id="walkthrough" hidden aria-labelledby="walk-title">
      <p class="kicker">Walkthrough</p>
      <h2 id="walk-title">See a run from the outside</h2>
      <div class="video-frame">
        <video id="walkvideo" controls preload="metadata" playsinline></video>
      </div>
    </section>

    <section aria-labelledby="stack-title">
      <p class="kicker">Built with</p>
      <h2 id="stack-title">The stack behind the demo</h2>
      <div class="chips">
        <span class="chip">Python</span>
        <span class="chip">FastAPI</span>
        <span class="chip">Pydantic</span>
        <span class="chip">Claude</span>
        <span class="chip">HubSpot</span>
        <span class="chip">Slack</span>
        <span class="chip">Vercel</span>
      </div>
    </section>

    <section aria-labelledby="limits-title">
      <p class="kicker">Limits and honesty</p>
      <h2 id="limits-title">What this demo is, and is not</h2>
      <p class="sub" id="limits-copy">The calls are synthetic sample data, written so extraction can be checked against a known transcript. They are not research on real companies. Live runs are limited to <span id="rate-hour">5</span> per network per hour and <span id="daily-cap">40</span> per day across everyone. HubSpot and Slack stay off unless the server has ENABLE_WRITES set. With writes off, the result says what it would write. About $0.01 per call on Haiku, from the project notes. The vague Fernworks discovery is supposed to stay sparse.</p>
    </section>
  </div>
</main>
<footer>
  <div class="wrap">
    <span>Built by Suraj Santlani — Growth &amp; GTM</span>
    <span>
      <a href="https://in.linkedin.com/in/freelancersuraj" target="_blank" rel="noopener">LinkedIn</a>
      ·
      <a href="https://github.com/rudegoat" target="_blank" rel="noopener">GitHub</a>
    </span>
  </div>
</footer>
<script id="sample-data" type="application/json">@@DATA@@</script>
<script>
const KEY_STORE = "gtm_demo_key";
const data = JSON.parse(document.getElementById("sample-data").textContent);
(function () {
  const incoming = new URLSearchParams(location.search).get("key");
  if (incoming && incoming.trim()) {
    localStorage.setItem(KEY_STORE, incoming.trim());
    history.replaceState({}, "", location.pathname);
  }
})();
function demoKey() { return (localStorage.getItem(KEY_STORE) || "").trim(); }
function renderKeyState() {
  const on = !!demoKey();
  const state = document.getElementById("keystate");
  state.textContent = on ? "Unlocked" : "Locked";
  state.className = "state " + (on ? "unlocked" : "locked");
}
function saveKey() {
  const input = document.getElementById("keyfield");
  const value = input.value.trim();
  if (!value) { input.focus(); return; }
  localStorage.setItem(KEY_STORE, value);
  input.value = "";
  input.placeholder = "Saved in this browser";
  document.getElementById("keycard").classList.remove("attention");
  renderKeyState();
}
document.getElementById("keysave").addEventListener("click", saveKey);
document.getElementById("keyfield").addEventListener("keydown", function (e) {
  if (e.key === "Enter") { e.preventDefault(); saveKey(); }
});
if (demoKey()) document.getElementById("keyfield").placeholder = "Saved in this browser";
renderKeyState();

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}
function pill(text, accent) {
  return el("span", accent ? "pill accent" : "pill", text);
}
function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }

function renderDetail(host, extraction, note) {
  clear(host);
  const head = el("div", "head");
  head.appendChild(el("h3", null, extraction.company));
  head.appendChild(pill(extraction.call_stage, true));
  head.appendChild(pill(extraction.sentiment, false));
  const confirmed = Object.values(extraction.meddpicc).filter(function (ev) {
    return ev.value && ev.confidence >= 0.8;
  }).length;
  head.appendChild(pill(confirmed + "/8 confirmed", false));
  host.appendChild(head);
  host.appendChild(el("p", "note", extraction.summary));
  if (extraction.competitors_mentioned && extraction.competitors_mentioned.length) {
    const row = el("div", "chips");
    extraction.competitors_mentioned.forEach(function (name) { row.appendChild(pill(name, false)); });
    host.appendChild(row);
  }
  const grid = el("div", "grid");
  Object.keys(extraction.meddpicc).forEach(function (key) {
    const ev = extraction.meddpicc[key];
    const card = el("article", "field");
    card.appendChild(el("div", "name", key.replace(/_/g, " ")));
    if (!ev.value) {
      card.appendChild(el("div", "value", "Not covered on this call"));
    } else {
      card.appendChild(el("div", "value", ev.value));
      if (ev.quote) {
        const quote = document.createElement("blockquote");
        quote.textContent = ev.quote;
        card.appendChild(quote);
      }
      const pct = Math.round((ev.confidence || 0) * 100);
      card.appendChild(el("div", "note", pct + "% confidence"));
      const bar = el("div", "bar");
      const fill = document.createElement("i");
      fill.style.width = pct + "%";
      bar.appendChild(fill);
      card.appendChild(bar);
    }
    grid.appendChild(card);
  });
  host.appendChild(grid);
  const money = extraction.deal_value || {};
  const time = extraction.timeline || {};
  const facts = el("div", "grid");
  facts.appendChild(factCard("Amount", money.amount, money.confidence, money.quote, money.basis, true));
  facts.appendChild(factCard("Close date", time.expected_close_date, time.confidence, time.quote, "", false));
  host.appendChild(facts);
  if (extraction.next_steps && extraction.next_steps.length) {
    host.appendChild(el("h3", null, "Next steps"));
    const list = el("ul", "list");
    extraction.next_steps.forEach(function (step) {
      list.appendChild(el("li", null, step.step + " — " + (step.owner || "unowned")));
    });
    host.appendChild(list);
  }
  if (extraction.risks && extraction.risks.length) {
    host.appendChild(el("h3", null, "Risks"));
    const list = el("ul", "list");
    extraction.risks.forEach(function (risk) { list.appendChild(el("li", null, risk)); });
    host.appendChild(list);
  }
  if (note) host.appendChild(el("p", "note", note));
}
function factCard(label, raw, confidence, quote, basis, isMoney) {
  const card = el("article", "field");
  card.appendChild(el("div", "name", label));
  const forecast = raw && confidence >= 0.7;
  let text = "Not discussed";
  if (forecast && isMoney) text = "$" + Number(raw).toLocaleString() + " would be written (confidence " + Math.round(confidence * 100) + "%)";
  else if (forecast) text = String(raw) + " would be written (confidence " + Math.round(confidence * 100) + "%)";
  else if (raw || quote) text = "Mentioned, not written. Confidence is below 0.7, so this stays out of the forecast.";
  card.appendChild(el("div", "value", text));
  if (basis) card.appendChild(el("div", "note", basis));
  if (quote) {
    const q = document.createElement("blockquote");
    q.textContent = quote;
    card.appendChild(q);
  }
  return card;
}

const sampleBody = document.getElementById("sample-body");
const detail = document.getElementById("sample-detail");
let selected = "";
function selectCall(call) {
  selected = call.call_id;
  Array.prototype.forEach.call(sampleBody.querySelectorAll("tr"), function (row) {
    row.setAttribute("aria-selected", row.dataset.id === call.call_id ? "true" : "false");
  });
  renderDetail(detail, call.extraction, data.provenance);
  const actions = el("div", "keyrow");
  const button = el("button", "btn ghost", "Show transcript");
  button.type = "button";
  const transcript = el("pre", "transcript");
  transcript.hidden = true;
  button.addEventListener("click", async function () {
    if (transcript.dataset.loaded) { transcript.hidden = !transcript.hidden; return; }
    button.disabled = true;
    transcript.hidden = false;
    transcript.textContent = "Loading transcript…";
    try {
      const res = await fetch("/transcript/" + encodeURIComponent(call.call_id));
      if (!res.ok) throw new Error("missing");
      const body = await res.json();
      transcript.textContent = body.transcript || "";
      transcript.dataset.loaded = "1";
    } catch (err) {
      transcript.textContent = "Could not load this transcript. Try again.";
    }
    button.disabled = false;
    button.textContent = "Show transcript";
  });
  actions.appendChild(button);
  detail.appendChild(actions);
  detail.appendChild(transcript);
}
data.calls.forEach(function (call) {
  const row = document.createElement("tr");
  row.dataset.id = call.call_id;
  row.appendChild(el("td", "mono", call.call_id));
  row.appendChild(el("td", null, call.company));
  const stage = document.createElement("td");
  stage.appendChild(pill(call.stage, false));
  row.appendChild(stage);
  const sentiment = document.createElement("td");
  sentiment.appendChild(pill(call.extraction.sentiment, false));
  row.appendChild(sentiment);
  row.appendChild(el("td", "num", call.confirmed + "/8"));
  const action = document.createElement("td");
  const view = el("button", "btn ghost small", "View");
  view.type = "button";
  view.setAttribute("aria-label", "View " + call.company + " " + call.stage);
  view.addEventListener("click", function () { selectCall(call); });
  action.appendChild(view);
  row.appendChild(action);
  sampleBody.appendChild(row);
});
const featured = data.calls.find(function (call) {
  return call.company === data.metrics.progression_company && call.confirmed === data.metrics.coverage_after;
}) || data.calls[0];
if (featured) selectCall(featured);

const threadBody = document.getElementById("thread-body");
data.threads.forEach(function (thread) {
  const row = document.createElement("tr");
  const last = thread.calls[thread.calls.length - 1];
  const first = thread.calls[0];
  row.appendChild(el("td", null, thread.company));
  row.appendChild(el("td", null, thread.calls.map(function (c) { return c.stage; }).join(" → ")));
  row.appendChild(el("td", "num", first.confirmed + "/8 → " + last.confirmed + "/8"));
  row.appendChild(el("td", null, last.delta_headline || "No follow-up delta"));
  threadBody.appendChild(row);
});

const tabs = [document.getElementById("tab-sample"), document.getElementById("tab-live")];
const panels = [document.getElementById("panel-sample"), document.getElementById("panel-live")];
function activate(index) {
  tabs.forEach(function (tab, i) {
    const on = i === index;
    tab.setAttribute("aria-selected", on ? "true" : "false");
    tab.tabIndex = on ? 0 : -1;
    panels[i].hidden = !on;
  });
}
tabs.forEach(function (tab, index) {
  tab.addEventListener("click", function () { activate(index); });
  tab.addEventListener("keydown", function (e) {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const next = e.key === "ArrowRight" ? (index + 1) % tabs.length : (index + tabs.length - 1) % tabs.length;
    activate(next);
    tabs[next].focus();
  });
});

const liveBody = document.getElementById("live-body");
const liveThreads = document.getElementById("live-threads");
const liveDetail = document.getElementById("live-detail");
function friendlyError(status, body) {
  if (status === 401) {
    document.getElementById("keycard").classList.add("attention");
    return "That access key was not accepted. Enter it in the access key field in Run live and press Save.";
  }
  const detail = body && body.detail;
  if (typeof detail === "string" && detail && detail.indexOf("Traceback") === -1) return detail;
  if (status === 429) return "This demo is rate limited right now. Sample results stay available with no key.";
  return "That run didn't finish. Nothing was written. Sample results stay available.";
}
function skeleton() {
  const box = el("div", "skel");
  box.setAttribute("aria-hidden", "true");
  box.appendChild(document.createElement("i"));
  const short = document.createElement("i");
  short.className = "short";
  box.appendChild(short);
  box.appendChild(document.createElement("i"));
  return box;
}
async function runLive(call, button) {
  liveDetail.hidden = false;
  clear(liveDetail);
  liveDetail.appendChild(el("p", "note", "Running " + call.company + "…"));
  liveDetail.appendChild(skeleton());
  button.disabled = true;
  try {
    const res = await fetch("/process", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Webhook-Secret": demoKey() },
      body: JSON.stringify({ call_id: call.call_id })
    });
    let body = {};
    try { body = await res.json(); } catch (err) { body = {}; }
    clear(liveDetail);
    if (!res.ok) {
      liveDetail.appendChild(el("p", "err", friendlyError(res.status, body)));
      return;
    }
    const note = body.wrote
      ? "Wrote deal " + (body.deal_id || "") + " and posted the Slack digest."
      : (body.would_write || "Would write: nothing recorded.");
    renderDetail(liveDetail, body.extraction, note);
    if (!body.wrote && body.would_write) {
      const box = el("div", "writebox");
      box.appendChild(el("strong", null, "Would write"));
      box.appendChild(el("p", "note", body.would_write));
      liveDetail.appendChild(box);
    }
  } catch (err) {
    clear(liveDetail);
    liveDetail.appendChild(el("p", "err", "The request didn't complete. Nothing was written."));
  } finally {
    button.disabled = false;
  }
}
data.calls.forEach(function (call) {
  const row = document.createElement("tr");
  row.appendChild(el("td", "mono", call.call_id));
  row.appendChild(el("td", null, call.company));
  const stage = document.createElement("td");
  stage.appendChild(pill(call.stage, false));
  row.appendChild(stage);
  row.appendChild(el("td", "num", call.confirmed + "/8"));
  const action = document.createElement("td");
  const button = el("button", "btn small", "Run extraction");
  button.type = "button";
  button.addEventListener("click", function () { runLive(call, button); });
  action.appendChild(button);
  row.appendChild(action);
  liveBody.appendChild(row);
});
data.threads.forEach(function (thread) {
  const row = document.createElement("tr");
  row.appendChild(el("td", "mono", thread.thread));
  row.appendChild(el("td", null, thread.company));
  const stage = document.createElement("td");
  stage.appendChild(pill(thread.calls.length + " calls", false));
  row.appendChild(stage);
  const action = document.createElement("td");
  const button = el("button", "btn ghost small", "Run thread");
  button.type = "button";
  button.addEventListener("click", async function () {
    liveDetail.hidden = false;
    clear(liveDetail);
    liveDetail.appendChild(el("p", "note", "Running the " + thread.company + " thread…"));
    liveDetail.appendChild(skeleton());
    button.disabled = true;
    try {
      const res = await fetch("/process-thread", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Webhook-Secret": demoKey() },
        body: JSON.stringify({ thread: thread.thread })
      });
      let body = {};
      try { body = await res.json(); } catch (err) { body = {}; }
      clear(liveDetail);
      if (!res.ok) {
        liveDetail.appendChild(el("p", "err", friendlyError(res.status, body)));
        return;
      }
      const list = el("div", null);
      (body.calls || []).forEach(function (item, index) {
        const block = el("div", "field");
        block.style.marginTop = "12px";
        const extraction = item.extraction;
        block.appendChild(el("div", "name", "Call " + (index + 1) + " · " + extraction.call_stage));
        block.appendChild(el("p", "note", extraction.summary));
        if (item.delta_headline) block.appendChild(el("p", null, item.delta_headline));
        if (!item.wrote && item.would_write) block.appendChild(el("p", "note", item.would_write));
        list.appendChild(block);
      });
      liveDetail.appendChild(el("h3", null, body.company + " thread"));
      liveDetail.appendChild(el("p", "note", body.wrote ? "Wrote each call in the thread." : "Writes are off. Each call lists what it would write."));
      liveDetail.appendChild(list);
    } catch (err) {
      clear(liveDetail);
      liveDetail.appendChild(el("p", "err", "The request didn't complete. Nothing was written."));
    } finally {
      button.disabled = false;
    }
  });
  action.appendChild(button);
  row.appendChild(action);
  liveThreads.appendChild(row);
});

fetch("/health").then(function (res) { return res.json(); }).then(function (health) {
  const state = document.getElementById("write-state");
  if (health.writes) {
    state.textContent = "ENABLE_WRITES is on for this server. A live run can update HubSpot and post to Slack.";
  }
  if (health.rate_per_hour) document.getElementById("rate-hour").textContent = String(health.rate_per_hour);
  if (health.daily_cap) document.getElementById("daily-cap").textContent = String(health.daily_cap);
}).catch(function () {});

(function () {
  const section = document.getElementById("walkthrough");
  const video = document.getElementById("walkvideo");
  fetch("/walkthrough.mp4", { method: "HEAD" }).then(function (res) {
    if (!res.ok) return;
    fetch("/walkthrough.jpg", { method: "HEAD" }).then(function (poster) {
      if (poster.ok) video.poster = "/walkthrough.jpg";
    }).catch(function () {});
    video.src = "/walkthrough.mp4";
    video.addEventListener("error", function () { section.hidden = true; });
    section.hidden = false;
  }).catch(function () { section.hidden = true; });
})();
</script>
</body>
</html>
"""
