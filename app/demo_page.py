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
    "Synthetic transcripts, saved from an earlier extraction. "
    "Private sales calls are not public, so these companies and people are fictional."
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
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Call Intel — sales call extraction</title>
<meta name="description" content="Turn a sales call into quote-backed MEDDPICC. Run a sample call live, or read the saved results.">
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
  --shadow: 0 1px 2px rgba(10,10,10,.04), 0 12px 32px rgba(10,10,10,.05);
  --mono: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  --sans: Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
  --pad: 24px;
  --section: 96px;
}
* { box-sizing: border-box; }
[hidden] { display: none !important; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: var(--sans);
  font-size: 16px;
  line-height: 26px;
}
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
a { color: var(--accent-ink); }
p { margin: 0; }
h1 {
  margin: 0;
  font-size: 48px;
  line-height: 56px;
  letter-spacing: -0.03em;
  font-weight: 600;
  max-width: 14em;
}
h2 {
  margin: 0 0 24px;
  font-size: 28px;
  line-height: 36px;
  letter-spacing: -0.02em;
  font-weight: 600;
}
h3 { margin: 0; font-size: 16px; line-height: 26px; font-weight: 600; }
.skip {
  position: absolute; left: 16px; top: -48px; background: var(--surface);
  padding: 8px 12px; border-radius: 8px; z-index: 40;
}
.skip:focus { top: 8px; }
.wrap {
  width: 100%;
  max-width: 1120px;
  margin-inline: auto;
  padding-left: max(var(--pad), env(safe-area-inset-left));
  padding-right: max(var(--pad), env(safe-area-inset-right));
}
.topbar {
  position: sticky; top: 0; z-index: 20;
  background: rgba(255,255,255,.92);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--border);
}
.topbar-inner {
  display: flex; align-items: center; justify-content: space-between;
  gap: 12px 16px; min-height: 64px; flex-wrap: wrap;
}
.brand {
  display: flex; align-items: center; gap: 8px; color: var(--text);
  text-decoration: none; font-weight: 600; white-space: nowrap;
}
.nav { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }
.nav a.quiet {
  color: var(--text); text-decoration: none; font-size: 16px; line-height: 26px;
  font-weight: 500; padding: 8px 10px; border-radius: 8px;
}
.nav a.quiet:hover { background: #F3F4F6; }
.btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 8px;
  background: var(--accent); color: #fff; border: 1px solid transparent;
  border-radius: 8px; padding: 10px 16px; font: inherit; font-size: 16px;
  line-height: 26px; font-weight: 600; text-decoration: none; cursor: pointer;
}
.btn:hover { background: #4338CA; }
.btn:disabled { opacity: .55; cursor: wait; }
.btn.ghost { background: var(--surface); color: var(--text); border-color: var(--border); }
.btn.ghost:hover { background: #F3F4F6; }
.btn.small { padding: 6px 12px; font-size: 13px; line-height: 20px; }
.hero { padding-top: 48px; }
.block { padding-top: var(--section); }
#demo, #walkthrough { scroll-margin-top: 80px; }
#live-detail { margin-top: 24px; }
.sub { margin-top: 16px; max-width: 40em; color: var(--muted); }
.actions { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 24px; }
.metrics {
  display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px; margin-top: 32px;
}
.metric, .card, .table-card, .detail, .field {
  background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
}
.metric, .card { box-shadow: var(--shadow); }
.metric { padding: 24px; min-width: 0; }
.metric .k, .hint, .note, .field .name, .small:not(.btn) {
  color: var(--muted); font-size: 13px; line-height: 20px; font-weight: 500;
}
a.btn:not(.ghost),
button.btn:not(.ghost) {
  background: #4F46E5;
  color: #fff;
}
a.btn:not(.ghost):hover,
button.btn:not(.ghost):hover {
  background: #4338CA;
  color: #fff;
}
a.btn:not(.ghost):focus-visible,
button.btn:not(.ghost):focus-visible {
  background: #4F46E5;
  color: #fff;
  outline: 2px solid #0A0A0A;
  outline-offset: 3px;
}
.metric .v {
  margin-top: 8px; font-size: 28px; line-height: 36px; font-weight: 600; letter-spacing: -0.03em;
}
.metric .c { margin-top: 8px; color: var(--muted); font-size: 13px; line-height: 20px; }
.stepper-scroll { max-width: 100%; }
.stepper {
  list-style: none; display: grid; grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 16px; margin: 0; padding: 0;
}
.stepper li { position: relative; min-width: 0; }
.stepper li:not(:last-child)::before {
  content: ""; position: absolute; top: 15px; left: 32px; right: 8px;
  height: 1px; background: var(--border);
}
.stepper .n {
  position: relative; z-index: 1;
  display: inline-flex; align-items: center; justify-content: center;
  width: 32px; height: 32px; border-radius: 999px; border: 1px solid var(--border);
  background: #fff; font-size: 13px; line-height: 20px; font-weight: 600;
}
.stepper h3 { margin: 12px 0 4px; }
.stepper p { color: var(--muted); font-size: 13px; line-height: 20px; }
.card { padding: 24px; min-width: 0; }
.demo-card { box-shadow: 0 1px 2px rgba(10,10,10,.04), 0 16px 40px rgba(10,10,10,.06); }
.honesty { color: var(--muted); margin-bottom: 24px; }
.tabs, .modes {
  display: flex; gap: 4px; padding: 4px; background: #F3F4F6; border-radius: 12px;
}
.tabs button, .modes button {
  flex: 1 1 auto; border: 0; background: transparent; color: var(--muted);
  font: inherit; font-size: 16px; line-height: 26px; font-weight: 600;
  padding: 8px 12px; border-radius: 8px; cursor: pointer; min-width: 0;
}
.tabs button[aria-selected="true"], .modes button[aria-checked="true"] {
  background: #fff; color: var(--text); box-shadow: 0 1px 2px rgba(10,10,10,.06);
}
#tab-live[aria-selected="true"] { background: var(--accent); color: #fff; }
.badge {
  display: inline-block; margin-left: 8px; padding: 0 8px; border-radius: 999px;
  background: var(--accent); color: #fff; font-size: 11px; line-height: 18px;
  font-weight: 600; vertical-align: 1px;
}
#tab-live[aria-selected="true"] .badge { background: #fff; color: var(--accent-ink); }
.panel { padding-top: 24px; }
.stack { display: flex; flex-direction: column; gap: 24px; }
.fields { display: flex; flex-direction: column; gap: 8px; }
.field-label { display: flex; align-items: center; gap: 8px; }
.field-label label, .check { font-weight: 600; }
.check { display: flex; align-items: center; gap: 8px; font-weight: 500; }
.info {
  width: 22px; height: 22px; border-radius: 999px; border: 1px solid var(--border);
  background: #fff; color: var(--muted); font: inherit; font-size: 13px; line-height: 20px;
  font-weight: 600; padding: 0; cursor: pointer; flex: 0 0 auto;
}
.info:hover { border-color: var(--accent); color: var(--accent-ink); }
.popover {
  border: 1px solid var(--border); border-radius: 12px; background: #FAFAFA; padding: 16px 16px 16px 20px;
}
.popover ol { margin: 8px 0 0; padding-left: 20px; }
.popover li { margin: 8px 0; }
.popover p { margin-top: 12px; }
input, select {
  width: 100%; min-width: 0; border: 1px solid var(--border); border-radius: 8px;
  padding: 10px 12px; font: inherit; font-size: 16px; line-height: 26px;
  background: #fff; color: var(--text);
}
input[type="checkbox"] { width: 16px; height: 16px; padding: 0; flex: 0 0 auto; }
input[aria-invalid="true"], select[aria-invalid="true"] { border-color: #B91C1C; }
.field-error {
  color: #991B1B; background: #FEF2F2; border: 1px solid #FECACA;
  border-radius: 8px; padding: 10px 12px; font-size: 13px; line-height: 20px;
}
.keyrow { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.keyrow input { flex: 1 1 180px; width: auto; }
.state { font-size: 13px; line-height: 20px; font-weight: 600; border-radius: 999px; padding: 2px 8px; border: 1px solid var(--border); }
.state.locked { background: #F3F4F6; color: var(--muted); }
.state.unlocked { background: #EEF2FF; color: var(--accent-ink); border-color: #E0E7FF; }
.keyrow.attention input { border-color: var(--accent); }
.form-actions { display: flex; flex-wrap: wrap; gap: 12px; }
.table-card { padding: 24px; min-width: 0; max-width: 100%; }
.table-card h3 { margin-bottom: 16px; }
.table-scroll { overflow-x: auto; max-width: 100%; }
table { width: 100%; border-collapse: collapse; min-width: 640px; }
th, td {
  padding: 10px 12px; text-align: left; font-size: 16px; line-height: 26px;
  border-bottom: 1px solid var(--border); vertical-align: middle;
  overflow-wrap: anywhere;
}
th {
  color: var(--muted); font-size: 13px; line-height: 20px; font-weight: 600;
  letter-spacing: .04em; text-transform: uppercase;
}
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
tbody tr:nth-child(even) { background: #FAFAFA; }
tbody tr:hover { background: #F3F4F6; }
tbody tr[aria-selected="true"] { background: #EEF2FF; }
.mono { font-family: var(--mono); font-size: 13px; line-height: 20px; }
.pill {
  display: inline-flex; align-items: center; border-radius: 999px;
  border: 1px solid var(--border); background: #FAFAFA; color: var(--text);
  padding: 2px 8px; font-size: 13px; line-height: 20px; font-weight: 500; white-space: nowrap;
}
.pill.accent { background: #EEF2FF; border-color: #E0E7FF; color: var(--accent-ink); }
.detail { margin-top: 0; padding: 24px; }
.head { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.head h3 { letter-spacing: -0.02em; }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
.field { padding: 16px; min-width: 0; }
.field .name { font-weight: 600; letter-spacing: .04em; text-transform: uppercase; }
.field .value { margin-top: 8px; }
.field blockquote {
  margin: 8px 0 0; color: var(--muted); font-size: 13px; line-height: 20px;
  border-left: 2px solid var(--border); padding-left: 8px;
}
.bar { height: 4px; background: #F3F4F6; border-radius: 999px; margin-top: 8px; }
.bar i { display: block; height: 4px; border-radius: 999px; background: var(--accent); }
.list { margin: 8px 0 0; padding-left: 18px; }
.list li { margin: 4px 0; }
.transcript {
  margin-top: 12px; max-height: 280px; overflow: auto; white-space: pre-wrap;
  background: #FAFAFA; border: 1px solid var(--border); border-radius: 12px;
  padding: 16px; font-size: 13px; line-height: 20px;
}
.skel { display: grid; gap: 8px; }
.skel i {
  display: block; height: 12px; border-radius: 6px;
  background: linear-gradient(90deg, #F3F4F6 0%, #E5E7EB 50%, #F3F4F6 100%);
  background-size: 200% 100%; animation: shine 1.2s ease-in-out infinite;
}
.skel i.short { width: 55%; }
@keyframes shine { from { background-position: 100% 0; } to { background-position: -100% 0; } }
.err, .ok { border-radius: 8px; padding: 10px 12px; }
.err { color: #991B1B; background: #FEF2F2; border: 1px solid #FECACA; }
.ok { color: #065F46; background: #ECFDF5; border: 1px solid #A7F3D0; }
.writebox { border: 1px solid var(--border); border-radius: 12px; padding: 16px; background: #FAFAFA; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.video-frame {
  position: relative; width: 100%; padding-top: 56.25%; background: #0A0A0A;
  border-radius: 12px; overflow: hidden;
}
.video-frame video { position: absolute; inset: 0; width: 100%; height: 100%; }
footer {
  margin-top: var(--section); border-top: 1px solid var(--border);
  padding: 24px 0 48px; color: var(--muted); font-size: 13px; line-height: 20px;
}
footer .wrap { display: flex; justify-content: space-between; gap: 12px 24px; flex-wrap: wrap; }
footer a { color: var(--muted); }
@media (max-width: 1023px) {
  .metrics { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 900px) {
  .stepper { grid-template-columns: 1fr; gap: 20px; }
  .stepper li:not(:last-child)::before { display: none; }
}
@media (max-width: 700px) {
  :root { --pad: 16px; --section: 64px; }
  h1 { font-size: 34px; line-height: 40px; }
  .hero { padding-top: 32px; }
  .grid { grid-template-columns: 1fr; }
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
  <section class="hero" aria-labelledby="outcome">
    <div class="wrap">
      <h1 id="outcome">Turn a sales call into MEDDPICC.</h1>
      <p class="sub">Each field keeps the quote behind it. Try a live run, or read the saved results.</p>
      <div class="actions">
        <a class="btn" href="#demo" id="try-live">Try it live</a>
        <a class="btn ghost" href="#walkthrough" id="watch-walk">Watch walkthrough</a>
      </div>
      <div class="metrics">
        <article class="metric"><div class="k">Sample calls</div><div class="v">@@CALLS@@</div><p class="c">Fixture corpus</p></article>
        <article class="metric"><div class="k">Accounts</div><div class="v">@@ACCOUNTS@@</div><p class="c">Named in the scripts</p></article>
        <article class="metric"><div class="k">Follow-up threads</div><div class="v">@@THREADS@@</div><p class="c">Compared call to call</p></article>
        <article class="metric"><div class="k">Coverage</div><div class="v">@@BEFORE@@/8 → @@AFTER@@/8</div><p class="c">@@CAPTION@@</p></article>
      </div>
    </div>
  </section>

  <section class="block" aria-labelledby="how">
    <div class="wrap">
      <h2 id="how">How it works</h2>
      <div class="stepper-scroll">
        <ol class="stepper">
          <li><span class="n">1</span><h3>Load</h3><p>Read the transcript.</p></li>
          <li><span class="n">2</span><h3>Extract</h3><p>Ask Claude for MEDDPICC JSON.</p></li>
          <li><span class="n">3</span><h3>Validate</h3><p>Check the shape, then retry.</p></li>
          <li><span class="n">4</span><h3>Diff</h3><p>Compare a follow-up with the prior call.</p></li>
          <li><span class="n">5</span><h3>Plan the write</h3><p>HubSpot and Slack stay off here.</p></li>
        </ol>
      </div>
    </div>
  </section>

  <section class="block" id="demo" aria-labelledby="demo-title">
    <div class="wrap">
      <h2 id="demo-title">Run a call</h2>
      <div class="card demo-card">
        <p class="honesty">Sample calls are synthetic transcripts. The companies and people are fictional, because private sales calls are not public.</p>
        <div class="tabs" role="tablist" aria-label="Demo mode">
          <button type="button" role="tab" id="tab-live" aria-selected="true" aria-controls="panel-live">Run live <span class="badge">Try it live</span></button>
          <button type="button" role="tab" id="tab-sample" aria-selected="false" aria-controls="panel-sample" tabindex="-1">Sample results</button>
        </div>
        <div id="panel-live" class="panel" role="tabpanel" aria-labelledby="tab-live">
          <form id="live-form" class="stack" autocomplete="off" novalidate>
            <div class="modes" role="radiogroup" aria-label="API key source">
              <button type="button" role="radio" id="mode-own" aria-checked="true">Use your own keys</button>
              <button type="button" role="radio" id="mode-demo" aria-checked="false" tabindex="-1">Demo access key</button>
            </div>
            <div id="own-fields" class="fields">
              <div class="field-label">
                <label for="ownkey">Anthropic API key</label>
                <button type="button" class="info" id="info-anthropic" aria-expanded="false" aria-controls="pop-anthropic" aria-label="How to create an Anthropic API key">i</button>
              </div>
              <div id="pop-anthropic" class="popover" role="dialog" aria-labelledby="pop-anthropic-title" hidden>
                <p id="pop-anthropic-title"><strong>Create an Anthropic key</strong></p>
                <ol>
                  <li>Open <a href="https://platform.claude.com/keys/api-keys" target="_blank" rel="noopener">platform.claude.com/keys/api-keys</a> and sign in.</li>
                  <li>Click Create key. If it offers other ways to connect, choose an API key. Name it, pick a short expiry, link it to yourself, and scope it to one workspace.</li>
                  <li>Copy the key. The console shows it once. Use a Developer key, not an Admin key.</li>
                  <li>Calls spend prepaid credits. New accounts sometimes show promotional credit on the Billing page; otherwise buy a few dollars at <a href="https://platform.claude.com/settings/billing" target="_blank" rel="noopener">platform.claude.com/settings/billing</a>. One extraction on Haiku is about $0.01. Set a low spend limit in the console before you run.</li>
                </ol>
                <p>The key is sent only with this request, never stored server-side or logged. It may stay in this browser's localStorage only if you tick Remember on this device.</p>
                <button type="button" class="btn ghost small pop-close">Close</button>
              </div>
              <input id="ownkey" type="password" autocomplete="off" spellcheck="false" autocapitalize="off" placeholder="sk-ant-..." aria-describedby="form-error">
              <label class="check" for="remember"><input id="remember" type="checkbox"> Remember on this device</label>
            </div>
            <div id="demo-fields" class="fields" hidden>
              <div class="field-label">
                <label for="keyfield">Demo access key</label>
                <button type="button" class="info" id="info-access" aria-expanded="false" aria-controls="pop-access" aria-label="How to request a demo access key">i</button>
              </div>
              <div id="pop-access" class="popover" role="dialog" aria-labelledby="pop-access-title" hidden>
                <p id="pop-access-title"><strong>Demo access key</strong></p>
                <p>Issued by Suraj. Email <a href="mailto:surajsantlaniwork@gmail.com">surajsantlaniwork@gmail.com</a> and ask for a Call Intel demo key.</p>
                <p>That key uses his Anthropic account, so those runs stay on the tighter demo limit.</p>
                <button type="button" class="btn ghost small pop-close">Close</button>
              </div>
              <div class="keyrow" id="keycard">
                <span class="state locked" id="keystate">Locked</span>
                <input id="keyfield" type="password" autocomplete="off" spellcheck="false" autocapitalize="off" placeholder="Demo access key" aria-label="Demo access key">
                <button type="button" class="btn ghost small" id="keysave">Save</button>
              </div>
            </div>
            <p id="form-error" class="field-error" hidden></p>
            <div class="fields">
              <label for="call-pick">Sample call</label>
              <select id="call-pick" name="call_id"></select>
            </div>
            <div class="form-actions">
              <button type="submit" class="btn" id="run-submit">Run extraction</button>
              <button type="button" class="btn ghost" id="run-thread" hidden>Run this thread</button>
            </div>
            <p id="run-status" class="hint" role="status"></p>
            <p class="hint" id="write-state">HubSpot and Slack stay off. Your key: <span id="byok-hour">20</span>/hour. Demo key: <span id="rate-hour">5</span>/hour and <span id="daily-cap">40</span>/day.</p>
          </form>
          <div id="live-detail" class="stack" aria-live="polite" hidden></div>
        </div>
        <div id="panel-sample" class="panel" role="tabpanel" aria-labelledby="tab-sample" hidden>
          <div class="stack">
            <div class="table-card">
              <h3>Deal threads</h3>
              <div class="table-scroll">
                <table>
                  <thead><tr><th>Account</th><th>Path</th><th class="num">Confirmed</th><th>What changed</th></tr></thead>
                  <tbody id="thread-body"></tbody>
                </table>
              </div>
            </div>
            <div class="table-card">
              <h3>Calls</h3>
              <div class="table-scroll">
                <table>
                  <thead><tr><th>Call</th><th>Account</th><th>Stage</th><th>Sentiment</th><th class="num">Confirmed</th><th></th></tr></thead>
                  <tbody id="sample-body"></tbody>
                </table>
              </div>
            </div>
            <div id="sample-detail" aria-live="polite"></div>
          </div>
        </div>
      </div>
    </div>
  </section>

  <section class="block" id="walkthrough" hidden aria-labelledby="walk-title">
    <div class="wrap">
      <h2 id="walk-title">Watch a run</h2>
      <div class="card">
        <p id="walk-missing" class="honesty" hidden>The walkthrough video is not on this server yet.</p>
        <div class="video-frame" id="walk-frame">
          <video id="walkvideo" controls preload="metadata" playsinline poster="/walkthrough.jpg"></video>
        </div>
      </div>
    </div>
  </section>
</main>
<footer>
  <div class="wrap">
    <span>Built by Suraj Santlani — Growth &amp; GTM. Python, FastAPI, Claude, HubSpot, and Slack.</span>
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
const OWN_KEY = "call_intel_own_key";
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
if (demoKey()) document.getElementById("keyfield").placeholder = "Saved in this browser";
const savedOwn = localStorage.getItem(OWN_KEY) || "";
if (savedOwn) {
  document.getElementById("ownkey").value = savedOwn;
  document.getElementById("remember").checked = true;
}
renderKeyState();

function setMode(which) {
  const own = which === "own";
  const ownBtn = document.getElementById("mode-own");
  const demoBtn = document.getElementById("mode-demo");
  ownBtn.setAttribute("aria-checked", own ? "true" : "false");
  demoBtn.setAttribute("aria-checked", own ? "false" : "true");
  ownBtn.tabIndex = own ? 0 : -1;
  demoBtn.tabIndex = own ? -1 : 0;
  document.getElementById("own-fields").hidden = !own;
  document.getElementById("demo-fields").hidden = own;
  showFormError("");
}
const modeButtons = [document.getElementById("mode-own"), document.getElementById("mode-demo")];
modeButtons.forEach(function (button, index) {
  button.addEventListener("click", function () {
    setMode(button === modeButtons[0] ? "own" : "demo");
  });
  button.addEventListener("keydown", function (e) {
    if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
    e.preventDefault();
    const next = modeButtons[(index + (e.key === "ArrowRight" ? 1 : modeButtons.length - 1)) % modeButtons.length];
    setMode(next === modeButtons[0] ? "own" : "demo");
    next.focus();
  });
});
if (savedOwn) setMode("own");
else if (demoKey()) setMode("demo");
else setMode("own");

function showFormError(text) {
  const node = document.getElementById("form-error");
  node.hidden = !text;
  node.textContent = text || "";
}
function ownKeyProblem(key) {
  if (!key) return "Enter an Anthropic API key, or switch to the demo access key.";
  if (key.indexOf("sk-ant-admin") === 0) return "Use a Developer API key, not an Admin key.";
  if (key.indexOf("sk-ant-") !== 0 || key.length < 23 || key.length > 227) {
    return "That doesn't look like an Anthropic API key. A Developer key starts with sk-ant-.";
  }
  const alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-";
  for (let i = 0; i < key.length; i++) {
    if (alphabet.indexOf(key.charAt(i)) === -1) {
      return "That doesn't look like an Anthropic API key. A Developer key starts with sk-ant-.";
    }
  }
  return "";
}
function credentials() {
  showFormError("");
  const own = document.getElementById("mode-own").getAttribute("aria-checked") === "true";
  if (own) {
    const input = document.getElementById("ownkey");
    const key = input.value.trim();
    const problem = ownKeyProblem(key);
    if (problem) {
      showFormError(problem);
      input.setAttribute("aria-invalid", "true");
      input.focus();
      return null;
    }
    input.removeAttribute("aria-invalid");
    if (document.getElementById("remember").checked) localStorage.setItem(OWN_KEY, key);
    else localStorage.removeItem(OWN_KEY);
    return { headers: { "Content-Type": "application/json" }, extra: { anthropic_api_key: key } };
  }
  const input = document.getElementById("keyfield");
  const typed = input.value.trim();
  if (typed) {
    localStorage.setItem(KEY_STORE, typed);
    input.value = "";
    input.placeholder = "Saved in this browser";
    document.getElementById("keycard").classList.remove("attention");
    renderKeyState();
  }
  if (!demoKey()) {
    showFormError("Enter the demo access key, or use your own Anthropic key.");
    input.setAttribute("aria-invalid", "true");
    input.focus();
    return null;
  }
  input.removeAttribute("aria-invalid");
  return {
    headers: { "Content-Type": "application/json", "X-Webhook-Secret": demoKey() },
    extra: {}
  };
}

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
      list.appendChild(el("li", null, step.step + " - " + (step.owner || "unowned")));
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
function selectCall(call) {
  Array.prototype.forEach.call(sampleBody.querySelectorAll("tr"), function (row) {
    row.setAttribute("aria-selected", row.dataset.id === call.call_id ? "true" : "false");
  });
  detail.className = "detail";
  renderDetail(detail, call.extraction, "");
  const actions = el("div", "form-actions");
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

const tabs = [document.getElementById("tab-live"), document.getElementById("tab-sample")];
const panels = [document.getElementById("panel-live"), document.getElementById("panel-sample")];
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
document.getElementById("try-live").addEventListener("click", function () {
  activate(0);
});

const pick = document.getElementById("call-pick");
data.calls.forEach(function (call) {
  const opt = document.createElement("option");
  opt.value = call.call_id;
  opt.textContent = call.call_id + " · " + call.company + " · " + call.stage;
  if (call.call_id === "call-01") opt.selected = true;
  pick.appendChild(opt);
});
function currentCall() {
  return data.calls.find(function (call) { return call.call_id === pick.value; }) || data.calls[0];
}
function threadFor(callId) {
  return data.threads.find(function (thread) {
    return thread.calls.some(function (call) { return call.call_id === callId; });
  });
}
function syncThreadButton() {
  const button = document.getElementById("run-thread");
  const thread = threadFor(currentCall().call_id);
  if (!thread) { button.hidden = true; return; }
  button.hidden = false;
  button.textContent = "Run " + thread.company + " thread";
  button.dataset.thread = thread.thread;
}
pick.addEventListener("change", syncThreadButton);
syncThreadButton();

const liveForm = document.getElementById("live-form");
const liveDetail = document.getElementById("live-detail");
const runStatus = document.getElementById("run-status");
function friendlyError(status, body) {
  const detailText = body && typeof body.detail === "string" ? body.detail : "";
  const safe = detailText && detailText.indexOf("Traceback") === -1 && detailText.indexOf("sk-ant") === -1;
  if (status === 401 && (!safe || detailText === "invalid access key")) {
    document.getElementById("keycard").classList.add("attention");
    return "That access key was not accepted. Enter it in the access key field in Run live and press Save.";
  }
  if (safe) return detailText;
  if (status === 429) return "This demo is rate limited right now. Sample results stay available.";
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
async function postRun(path, body, button, idleLabel, pendingLabel) {
  const creds = credentials();
  if (!creds) return;
  const payload = Object.assign({}, body, creds.extra);
  liveDetail.hidden = false;
  clear(liveDetail);
  runStatus.textContent = pendingLabel;
  liveDetail.appendChild(skeleton());
  button.disabled = true;
  button.textContent = "Running…";
  liveForm.setAttribute("aria-busy", "true");
  try {
    const res = await fetch(path, { method: "POST", headers: creds.headers, body: JSON.stringify(payload) });
    let parsed = {};
    try { parsed = await res.json(); } catch (err) { parsed = {}; }
    clear(liveDetail);
    runStatus.textContent = "";
    if (!res.ok) {
      liveDetail.appendChild(el("p", "err", friendlyError(res.status, parsed)));
      return;
    }
    liveDetail.appendChild(el("p", "ok", "Extraction finished."));
    return parsed;
  } catch (err) {
    clear(liveDetail);
    runStatus.textContent = "";
    liveDetail.appendChild(el("p", "err", "The request didn't complete. Nothing was written."));
    return null;
  } finally {
    button.disabled = false;
    button.textContent = idleLabel;
    liveForm.removeAttribute("aria-busy");
  }
}
liveForm.addEventListener("submit", async function (e) {
  e.preventDefault();
  const call = currentCall();
  const button = document.getElementById("run-submit");
  const parsed = await postRun("/process", { call_id: call.call_id }, button, "Run extraction", "Running " + call.company + "…");
  if (!parsed || !parsed.extraction) return;
  const note = parsed.wrote
    ? "Wrote deal " + (parsed.deal_id || "") + " and posted the Slack digest."
    : (parsed.would_write || "Would write: nothing recorded.");
  const block = el("div", "detail");
  renderDetail(block, parsed.extraction, note);
  liveDetail.appendChild(block);
  if (!parsed.wrote && parsed.would_write) {
    const box = el("div", "writebox");
    box.appendChild(el("strong", null, "Would write"));
    box.appendChild(el("p", "note", parsed.would_write));
    liveDetail.appendChild(box);
  }
  liveDetail.scrollIntoView({behavior: "smooth", block: "nearest"});
});
document.getElementById("run-thread").addEventListener("click", async function () {
  const button = document.getElementById("run-thread");
  const idle = button.textContent;
  const thread = threadFor(currentCall().call_id);
  if (!thread) return;
  const parsed = await postRun("/process-thread", { thread: thread.thread }, button, idle, "Running the " + thread.company + " thread…");
  if (!parsed) return;
  const list = el("div", "stack");
  (parsed.calls || []).forEach(function (item, index) {
    const block = el("div", "field");
    const extraction = item.extraction;
    block.appendChild(el("div", "name", "Call " + (index + 1) + " · " + extraction.call_stage));
    block.appendChild(el("p", "note", extraction.summary));
    if (item.delta_headline) block.appendChild(el("p", null, item.delta_headline));
    if (!item.wrote && item.would_write) block.appendChild(el("p", "note", item.would_write));
    list.appendChild(block);
  });
  liveDetail.appendChild(el("h3", null, (parsed.company || thread.company) + " thread"));
  liveDetail.appendChild(el("p", "note", parsed.wrote ? "Wrote each call in the thread." : "Writes are off. Each call lists what it would write."));
  liveDetail.appendChild(list);
  liveDetail.scrollIntoView({behavior: "smooth", block: "nearest"});
});

function closePopovers(except) {
  document.querySelectorAll(".info").forEach(function (btn) {
    const panel = document.getElementById(btn.getAttribute("aria-controls"));
    if (!panel || panel === except) return;
    panel.hidden = true;
    btn.setAttribute("aria-expanded", "false");
  });
}
document.querySelectorAll(".info").forEach(function (btn) {
  const panel = document.getElementById(btn.getAttribute("aria-controls"));
  btn.addEventListener("click", function (e) {
    e.stopPropagation();
    const open = btn.getAttribute("aria-expanded") === "true";
    closePopovers(null);
    if (!open) {
      panel.hidden = false;
      btn.setAttribute("aria-expanded", "true");
      const close = panel.querySelector(".pop-close");
      if (close) close.focus();
    }
  });
  panel.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      panel.hidden = true;
      btn.setAttribute("aria-expanded", "false");
      btn.focus();
    }
  });
  const close = panel.querySelector(".pop-close");
  if (close) close.addEventListener("click", function () {
    panel.hidden = true;
    btn.setAttribute("aria-expanded", "false");
    btn.focus();
  });
});
document.addEventListener("click", function (e) {
  if (e.target.closest && (e.target.closest(".info") || e.target.closest(".popover"))) return;
  closePopovers(null);
});
document.addEventListener("keydown", function (e) {
  if (e.key === "Escape") closePopovers(null);
});

fetch("/health").then(function (res) { return res.json(); }).then(function (health) {
  if (health.rate_per_hour) document.getElementById("rate-hour").textContent = String(health.rate_per_hour);
  if (health.daily_cap) document.getElementById("daily-cap").textContent = String(health.daily_cap);
  if (health.byok_rate_per_hour) document.getElementById("byok-hour").textContent = String(health.byok_rate_per_hour);
  if (health.writes) {
    document.getElementById("write-state").textContent = "HubSpot and Slack writes are on for this server.";
  }
}).catch(function () {});

document.getElementById("watch-walk").addEventListener("click", function () {
  const section = document.getElementById("walkthrough");
  if (!section.hidden) return;
  section.hidden = false;
  const video = document.getElementById("walkvideo");
  if (!video.getAttribute("src")) {
    document.getElementById("walk-missing").hidden = false;
    document.getElementById("walk-frame").hidden = true;
  }
});
(function () {
  const section = document.getElementById("walkthrough");
  const video = document.getElementById("walkvideo");
  fetch("/walkthrough.mp4", { method: "HEAD" }).then(function (res) {
    if (!res.ok) return;
    fetch("/walkthrough.jpg", { method: "HEAD" }).then(function (poster) {
      if (poster.ok) video.poster = "/walkthrough.jpg";
    }).catch(function () {});
    video.src = "/walkthrough.mp4";
    document.getElementById("walk-missing").hidden = true;
    document.getElementById("walk-frame").hidden = false;
    video.addEventListener("error", function () { section.hidden = true; });
    section.hidden = false;
  }).catch(function () { section.hidden = true; });
})();
</script>
</body>
</html>
"""
