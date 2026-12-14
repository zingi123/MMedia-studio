// Optional UI click-through: needs `npm i jsdom`. Run: python tests/serve_fake.py <tmpdir>  (prints a port), then: node tests/ui_smoke.js <port> <tmpdir>
const { JSDOM } = require("jsdom");
const port = process.argv[2], tmp = process.argv[3], base = `http://127.0.0.1:${port}/`;
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const dom = await JSDOM.fromURL(base, { runScripts: "dangerously", resources: "usable", pretendToBeVisual: true, beforeParse(w) {
    w.fetch = (u, o) => fetch(new URL(u, base), o); w.alert = m => { w.__alerts = (w.__alerts || []).concat(m); };
    w.prompt = () => "Voice1"; w.HTMLMediaElement.prototype.play = () => Promise.resolve();
  }});
  const w = dom.window, d = w.document, $ = s => d.querySelector(s);
  const ok = (c, m) => { if (!c) { console.log("FAIL:", m); process.exitCode = 1; } else console.log("ok  :", m); };
  await sleep(700);
  ok(d.querySelectorAll("[data-go]").length === 2 && !$("#home").hidden, "home shows the two buttons");
  // ---- Normal
  $('[data-go=normal]').click(); await sleep(500);
  ok(!$("#panel").hidden && /Normal/.test($("#panel h1").textContent), "Normal panel opens");
  ok(!$("#tokens"), "Normal has no Hugging Face block");
  $("#vtext").value = `"${tmp}/a.mp4"\n${tmp}/b.mp4`; $('[data-act=addText]').click(); await sleep(100);
  ok(d.querySelectorAll("#vlist .item").length === 2, "2 videos added from pasted paths");
  d.querySelectorAll('[data-act=vdown]')[0].click(); await sleep(50);
  ok($("#vlist .item .t").textContent.endsWith("b.mp4"), "move down changes the order");
  $('[data-k=out_dir]').value = `${tmp}/out`; $('[data-k=cache_dir]') && 0;
  d.querySelector('input[name=dest][value=drive]').click(); await sleep(50);
  ok($("#drivebox").style.display !== "none", "Drive fields appear when Drive is chosen");
  d.querySelector('input[name=dest][value=local]').click(); await sleep(50);
  ok($("#drivebox").style.display === "none", "Drive fields hide for local");
  $('[data-act=preflight]').click(); await sleep(500);
  ok(/fake engines/.test($("#pre").textContent) && /demo warning/.test($("#pre").textContent), "preflight shows ✓ and ! lines");
  const demucs = $('[data-k=demucs]'); demucs.checked = false;
  $('[data-act=start]').click(); await sleep(3500);
  ok(/\[(done|review)\]/.test($("#results").textContent), "results list appears after the batch: " + $("#results").textContent.replace(/\s+/g, " ").slice(0, 120));
  ok(/(រឿងពេញ)/.test($("#results").textContent), "hook title (រឿងពេញ) is shown");
  ok(/Batch Auto Dub Normal/.test($("#log").textContent), "log shows the batch report");
  // ---- Review
  $('[data-act=review]').click(); await sleep(700);
  ok(!$("#overlay").hidden && $("#rsel") && d.querySelectorAll("#rsel option").length === 2, "review lists both videos");
  $("#ronly").checked = false; $("#ronly").dispatchEvent(new w.Event("change")); await sleep(100);
  const tas = d.querySelectorAll("#rtab textarea"); ok(tas.length > 0, "review table has editable Khmer lines (" + tas.length + ")");
  tas[0].value = "កែថ្មី"; $("#rredo").click(); await sleep(2500);
  const first = d.querySelector("#rtab textarea"); ok(first && first.value === "កែថ្មី", "after fixing, the saved line shows the new text");
  $("#rclose").click();
  // ---- Premium
  $("#brand").click(); await sleep(100);
  ok(!$("#home").hidden, "brand link returns home");
  $('[data-go=premium]').click(); await sleep(500);
  ok(/Premium/.test($("#panel h1").textContent) && $("#tokens") && $("#voices"), "Premium panel has tokens + voices");
  $("#tokens").value = "hf_aaaa1111\nhf_bbbb2222"; $('[data-act=saveTokens]').click(); await sleep(600);
  ok(/…1111/.test($("#tokstat").textContent) && /…2222/.test($("#tokstat").textContent), "token ring status shows 2 tokens: " + $("#tokstat").textContent.replace(/\s+/g, " ").slice(0, 80));
  ok(d.querySelector('[data-k=clone_mode]').value === "local_first" && d.querySelector('[data-k=emotion_strength]').value === "1", "Premium defaults: local-first clone, mild emotion");
  console.log(process.exitCode ? "UI TEST FAILED" : "UI TEST PASSED", (w.__alerts || []).length ? "alerts: " + w.__alerts : "");
  process.exit(process.exitCode || 0);
})().catch(e => { console.log("ERROR", e); process.exit(2); });
