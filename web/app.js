"use strict";
const TOKEN = document.querySelector('meta[name=token]').content;
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const S = {mode: null, opts: {}, videos: {normal: [], premium: []}, since: 0, st: {state: "idle"}, tokens: [], has_key: false, drive: false, poll: null, log: "", review: null};

async function api(path, body) {
  const url = path + (path.includes("?") ? "&" : "?") + "t=" + encodeURIComponent(TOKEN);
  const r = await fetch(url, body === undefined ? {headers: {"X-Token": TOKEN}} :
    {method: "POST", headers: {"X-Token": TOKEN, "Content-Type": "application/json"}, body: JSON.stringify(body)});
  const j = await r.json().catch(() => ({error: "bad answer"}));
  if (!r.ok) throw new Error(j.error || r.status);
  return j;
}
const fileUrl = p => "/api/file?path=" + encodeURIComponent(p) + "&t=" + encodeURIComponent(TOKEN);
const toast = m => { S.log += m + "\n"; const el = $("#log"); if (el) { el.textContent = S.log; el.scrollTop = el.scrollHeight; } };

// ---------------------------------------------------------------- field helpers (value is read back by collect())
const T = (k, label, ph = "", t = "str", type = "text") => `<div class="row grow"><label>${label}</label><input type="${type}" data-k="${k}" data-t="${t}" placeholder="${esc(ph)}" value="${esc(S.opts[S.mode][k])}"></div>`;
const N = (k, label, min, max, step, t = "float") => `<div class="row"><label>${label}</label><input type="number" data-k="${k}" data-t="${t}" min="${min}" max="${max}" step="${step}" value="${S.opts[S.mode][k]}"></div>`;
const C = (k, label) => `<label class="chk"><input type="checkbox" data-k="${k}" data-t="bool" ${S.opts[S.mode][k] ? "checked" : ""}> ${label}</label>`;
const SEL = (k, label, items, t = "str") => `<div class="row"><label>${label}</label><select data-k="${k}" data-t="${t}">` +
  items.map(([v, l]) => `<option value="${v}" ${String(S.opts[S.mode][k]) === String(v) ? "selected" : ""}>${l}</option>`).join("") + `</select></div>`;

function render() {
  const m = S.mode, o = S.opts[m];
  const prem = m === "premium";
  $("#home").hidden = true; const p = $("#panel"); p.hidden = false;
  p.innerHTML = `
  <button class="back" data-act="home">← ត្រឡប់</button>
  <h1>Auto Batch Dub — ${prem ? "Premium" : "Normal"}</h1>
  <div id="banner"></div>

  <div class="sec"><h2>1 · វីដេអូ <span class="hint">(ដំណើរការតាមលំដាប់ក្នុងបញ្ជី)</span></h2>
    <div class="row"><button data-act="pickVideos">+ ជ្រើសវីដេអូ…</button><button data-act="sortAZ">A→Z</button><button data-act="clearVideos" class="danger">លុបទាំងអស់</button></div>
    <textarea id="vtext" placeholder="ឬបិទភ្ជាប់ path វីដេអូ មួយបន្ទាត់មួយ (ប្រើពេលគ្មានប៊ូតុងជ្រើស)"></textarea>
    <div class="row"><button data-act="addText">+ បន្ថែមពីអត្ថបទ</button></div>
    <div class="list" id="vlist"></div>
  </div>

  <div class="sec"><h2>2 · របៀប Export</h2>
    ${["sub_voice|វីដេអូ + សំឡេងខ្មែរ + អក្សរខ្មែរ (burn)", "voice|វីដេអូ + សំឡេងខ្មែរ (គ្មានអក្សរ)", "audio|MP3 សំឡេងខ្មែរតែប៉ុណ្ណោះ"].map(s => {
      const [k, l] = s.split("|"); return `<label class="chk"><input type="checkbox" data-export="${k}" ${o.exports.includes(k) ? "checked" : ""}> ${l}</label>`; }).join("")}
  </div>

  <div class="sec"><h2>3 · រក្សាទុកនៅណា <span class="hint">(ឈ្មោះឯកសារ = ចំណងជើង Hook)</span></h2>
    <div class="row"><label class="chk"><input type="radio" name="dest" value="local" ${o.dest === "local" ? "checked" : ""}> Folder ក្នុង PC</label>
      <label class="chk"><input type="radio" name="dest" value="drive" ${o.dest === "drive" ? "checked" : ""}> Google Drive (folder តែមួយជានិច្ច)</label></div>
    <div class="row grow"><label>Folder (PC)</label><input type="text" data-k="out_dir" data-t="str" value="${esc(o.out_dir)}"><button data-act="pickFolder">…</button></div>
    <div id="drivebox">
      <div class="row grow"><label>Drive client json</label><input type="text" data-k="drive_client_secret" data-t="str" value="${esc(o.drive_client_secret)}"><button data-act="pickJson">…</button></div>
      ${T("drive_folder", "Drive folder", "MediaStudio Normal")}
      ${C("drive_full_access", "អនុញ្ញាតប្រើ folder ដែលមានស្រាប់ណាមួយ (សិទ្ធិធំជាង)")}
      ${C("keep_local", "រក្សាច្បាប់ចម្លងក្នុង PC ផង")}
      <div class="row"><button data-act="driveConnect">ភ្ជាប់ Google Drive</button><span class="pill ${S.drive ? "ok" : ""}">${S.drive ? "ភ្ជាប់រួច" : "មិនទាន់ភ្ជាប់"}</span></div>
    </div>
  </div>

  ${prem ? premiumBlocks(o) : ""}

  <div class="sec"><h2>${prem ? "7" : "4"} · ជម្រើសផ្សេង</h2>
    <div class="row grow"><label>Gemini API key</label><input type="password" id="key" placeholder="${S.has_key ? "មាន key រួច (វាយដើម្បីប្តូរ)" : "ដាក់ key"}"><button data-act="saveKey">រក្សាទុក</button></div>
    ${C("demucs", "រក្សាភ្លេង/សំឡេងបរិយាកាសដើម (Demucs លើ GPU/PC)")}
    ${C("title_ai", "ចំណងជើង Hook + Description + Hashtag ដោយ AI")}
    ${T("title_prefix", "Prefix ចំណងជើង", "(រឿងពេញ)")}
    ${SEL("after", "ពេលចប់", [["stay", "នៅបើកកុំព្យូទ័រ"], ["sleep", "Sleep"], ["shutdown", "Shutdown"]])}
    <label class="chk"><input type="checkbox" id="pilot"> Pilot ៖ dub 60 វិនាទីដំបូងនៃវីដេអូទី 1 ឲ្យស្តាប់មុនបន្ត batch</label>
  </div>

  <div class="bar">
    <button class="pri" data-act="start" id="startBtn">▶ Start</button>
    <button data-act="stop" id="stopBtn" class="danger" disabled>■ Stop</button>
    <button data-act="preflight">ពិនិត្យមុន (Preflight)</button>
    <button data-act="review">✎ ពិនិត្យ / កែបន្ទាត់</button>
    <progress id="prog" value="0" max="1" hidden></progress><span id="stat" class="hint"></span>
  </div>
  <div id="pre"></div><div id="results"></div>
  <pre id="log">${esc(S.log)}</pre>`;
  renderVideos(); syncDest();
}

function premiumBlocks(o) {
  const tk = S.tokens.map(t => `#${t.n} ${t.tail} <span class="pill ${t.state === "ready" ? "ok" : t.state === "invalid" ? "bad" : "warn"}">${esc(t.state)}${t.current ? " ◀" : ""}</span>`).join(" · ") || "មិនទាន់មាន token";
  return `
  <div class="sec"><h2>4 · Hugging Face tokens <span class="hint">(វិលជារង្វង់៖ អស់ quota → token បន្ទាប់ → … → ចុងក្រោយ → ត្រឡប់ទៅដើម)</span></h2>
    <textarea id="tokens" placeholder="hf_xxx… មួយបន្ទាត់មួយ token"></textarea>
    <div class="row"><button data-act="saveTokens">រក្សាទុក + មើលស្ថានភាព</button><span id="tokstat" class="hint">${tk}</span></div>
    ${T("hf_space", "Space", "ទទេ = ដូច settings ចាស់")}${T("diar_token", "pyannote token", "ទទេ = token ទី 1", "str", "password")}
  </div>
  <div class="sec"><h2>5 · សំឡេងមនុស្សពិត (reference សម្រាប់ clone)</h2>
    <div class="row"><button data-act="addVoice" data-g="male">+ សំឡេងប្រុស</button><button data-act="addVoice" data-g="female">+ សំឡេងស្រី</button></div>
    <div class="list" id="voices"></div>
    <div class="hint">ណែនាំ៖ មនុស្សតែមួយនាក់ ស្អាត គ្មានភ្លេង 6–15 វិនាទី។ ចុច ▶ សាកស្តាប់ខ្មែរមុនរត់ batch។</div><audio id="vplay" controls hidden></audio>
  </div>
  <div class="sec"><h2>6 · ច្បាប់ Premium</h2>
    ${SEL("emotion_strength", "អារម្មណ៍", [[0, "Neutral · គ្មាន"], [1, "Mild · ស្រាល (ណែនាំ)"], [2, "Medium · មធ្យម"]], "int")}
    ${N("pause_split", "ផ្អាក ≥ (វិ) → បន្ទាត់ថ្មី", 0.3, 5, 0.1)}${N("max_line", "បន្ទាត់វែងបំផុត (វិ)", 3, 15, 0.5)}
    ${SEL("whisper_model", "Whisper", [["small", "small"], ["medium", "medium"], ["large-v3", "large-v3"]])}
    ${SEL("clone_mode", "Clone", [["local_first", "Local GPU មុន (គ្មាន quota) → HF ជាបម្រុង"], ["hf_only", "Hugging Face តែប៉ុណ្ណោះ"], ["local_only", "Local GPU តែប៉ុណ្ណោះ"]])}
    ${T("series", "Series", "ឈ្មោះរឿង — ឈ្មោះតួអង្គដូចគ្នាគ្រប់ភាគ")}
    ${N("clone_threads", "Clone ព្រមគ្នា", 1, 6, 1, "int")}
    ${C("use_ocr", "ប្រើអក្សរលើអេក្រង់ (OCR) ឲ្យត្រឹមត្រូវជាង")}${C("director_ai", "AI Director វាយតម្លៃ (merge / ភេទ / អារម្មណ៍)")}
  </div>`;
}

// ---------------------------------------------------------------- collect / lists
function collect() {
  const o = S.opts[S.mode];
  document.querySelectorAll("#panel [data-k]").forEach(el => {
    const t = el.dataset.t; let v;
    if (t === "bool") v = el.checked; else if (t === "int") v = parseInt(el.value, 10) || 0;
    else if (t === "float") v = parseFloat(el.value) || 0; else v = el.value.trim();
    o[el.dataset.k] = v;
  });
  o.exports = [...document.querySelectorAll("#panel [data-export]")].filter(e => e.checked).map(e => e.dataset.export);
  const d = document.querySelector("#panel input[name=dest]:checked"); o.dest = d ? d.value : "local";
  return o;
}
function renderVideos() {
  const v = S.videos[S.mode], el = $("#vlist");
  el.innerHTML = v.length ? v.map((p, i) => `<div class="item"><span class="n">${i + 1}</span><span class="t">${esc(p)}</span>
    <button data-act="vup" data-i="${i}">↑</button><button data-act="vdown" data-i="${i}">↓</button><button data-act="vdel" data-i="${i}" class="danger">✕</button></div>`).join("")
    : `<div class="empty">មិនទាន់មានវីដេអូ</div>`;
  if (S.mode === "premium") renderVoices();
}
function renderVoices() {
  const el = $("#voices"); if (!el) return;
  const v = S.opts.premium.voices || [];
  el.innerHTML = v.length ? v.map((x, i) => `<div class="item"><span class="t"><b>${esc(x.name)}</b> · ${x.gender === "male" ? "ប្រុស" : "ស្រី"}</span>
    <button data-act="testVoice" data-i="${i}">▶ សាក</button><button data-act="delVoice" data-i="${i}" class="danger">✕</button></div>`).join("")
    : `<div class="empty">មិនទាន់មានសំឡេង</div>`;
}
function syncDest() {
  const d = document.querySelector("#panel input[name=dest]:checked");
  const b = $("#drivebox"); if (b) b.style.display = d && d.value === "drive" ? "" : "none";
}

// ---------------------------------------------------------------- actions
async function pick(kind) { const r = await api("/api/pick", {kind}); if (r.error) { alert(r.error); return []; } return r.paths || []; }
const ACT = {
  home() { stopPoll(); S.mode = null; $("#panel").hidden = true; $("#home").hidden = false; },
  async pickVideos() { collect(); S.videos[S.mode].push(...(await pick("files")).filter(p => !S.videos[S.mode].includes(p))); renderVideos(); },
  addText() { const ta = $("#vtext"); const add = ta.value.split(/\r?\n/).map(s => s.trim().replace(/^"|"$/g, "")).filter(Boolean); S.videos[S.mode].push(...add.filter(p => !S.videos[S.mode].includes(p))); ta.value = ""; renderVideos(); },
  sortAZ() { S.videos[S.mode].sort(); renderVideos(); },
  clearVideos() { S.videos[S.mode] = []; renderVideos(); },
  vup(e) { const i = +e.dataset.i, v = S.videos[S.mode]; if (i > 0) [v[i - 1], v[i]] = [v[i], v[i - 1]]; renderVideos(); },
  vdown(e) { const i = +e.dataset.i, v = S.videos[S.mode]; if (i < v.length - 1) [v[i + 1], v[i]] = [v[i], v[i + 1]]; renderVideos(); },
  vdel(e) { S.videos[S.mode].splice(+e.dataset.i, 1); renderVideos(); },
  async pickFolder() { const p = (await pick("folder"))[0]; if (p) document.querySelector('[data-k=out_dir]').value = p; },
  async pickJson() { const p = (await pick("json"))[0]; if (p) document.querySelector('[data-k=drive_client_secret]').value = p; },
  async driveConnect() { try { await api("/api/drive/connect", {options: collect()}); S.drive = true; render(); toast("✓ ភ្ជាប់ Google Drive"); } catch (e) { alert(e.message); } },
  async saveKey() { const k = $("#key").value.trim(); if (!k) return; await api("/api/key", {key: k}); S.has_key = true; $("#key").value = ""; $("#key").placeholder = "មាន key រួច"; toast("✓ រក្សាទុក Gemini key"); },
  async saveTokens() { collect(); const r = await api("/api/tokens", {text: $("#tokens").value}); S.tokens = r.tokens; $("#tokens").value = ""; render(); toast(`✓ ${r.tokens.length} token`); },
  addVoice(e) {
    const g = e.dataset.g, inp = document.createElement("input"); inp.type = "file"; inp.accept = "audio/*";
    inp.onchange = async () => {
      const f = inp.files[0]; if (!f) return;
      const name = prompt("ឈ្មោះសំឡេង", f.name.replace(/\.[^.]+$/, "")); if (!name) return;
      const ext = (f.name.match(/\.[^.]+$/) || [".wav"])[0];
      const r = await fetch(`/api/upload_voice?name=${encodeURIComponent(name)}&gender=${g}&ext=${encodeURIComponent(ext)}&t=${encodeURIComponent(TOKEN)}`, {method: "POST", headers: {"X-Token": TOKEN}, body: f});
      const j = await r.json(); if (!r.ok) return alert(j.error);
      const v = S.opts.premium.voices = (S.opts.premium.voices || []).filter(x => x.name !== name); v.push(j.voice); renderVoices();
      if (j.warnings.length) alert(j.warnings.join("\n"));
    };
    inp.click();
  },
  delVoice(e) { S.opts.premium.voices.splice(+e.dataset.i, 1); renderVoices(); },
  async testVoice(e) { const v = S.opts.premium.voices[+e.dataset.i]; await api("/api/test_voice", {options: collect(), ref: v.ref}); S.waitAudio = true; toast("… កំពុងបង្កើតសំឡេងសាកល្បង"); startPoll(); },
  async preflight() { const r = await api("/api/preflight", {mode: S.mode, options: collect(), videos: S.videos[S.mode]}); $("#pre").innerHTML = `<div class="sec">${r.results.map(([l, m]) => `<div class="${l}">${l === "ok" ? "✓" : l === "warn" ? "!" : "✗"} ${esc(m)}</div>`).join("")}</div>`; },
  async start() {
    const o = collect(); if (!S.videos[S.mode].length) return alert("ជ្រើសវីដេអូសិន");
    try { await api("/api/save", {mode: S.mode, options: o}); S.since = 0; S.log = ""; $("#log").textContent = ""; $("#pre").innerHTML = ""; $("#results").innerHTML = "";
      await api("/api/start", {mode: S.mode, options: o, videos: S.videos[S.mode], pilot: $("#pilot").checked}); startPoll(); } catch (e) { alert(e.message); }
  },
  async stop() { await api("/api/stop", {}); },
  async review() { collect(); await api("/api/save", {mode: S.mode, options: S.opts[S.mode]}); openReview(); },
};
document.addEventListener("click", e => {
  const g = e.target.closest("[data-go]"); if (g) { go(g.dataset.go); return; }
  const a = e.target.closest("[data-act]"); if (a && ACT[a.dataset.act]) { Promise.resolve(ACT[a.dataset.act](a)).catch(err => alert(err.message)); }
  if (e.target.name === "dest") syncDest();
});
$("#brand").addEventListener("click", e => { e.preventDefault(); ACT.home(); });

async function go(mode) {
  S.mode = mode; render();
  const o = S.opts[mode]; if (mode === "premium") renderVoices();
  startPoll();
}

// ---------------------------------------------------------------- polling the running job
function startPoll() { if (!S.poll) S.poll = setInterval(tick, 1000); tick(); }
function stopPoll() { clearInterval(S.poll); S.poll = null; }
async function tick() {
  let s; try { s = await api("/api/status?since=" + S.since); } catch (e) { return; }
  S.since = s.next; if (s.lines.length) toast(s.lines.join("\n"));
  S.st = s;
  if (!S.mode) return;
  const run = s.busy || ["pilot", "running", "pilot_ready"].includes(s.state);
  const sb = $("#startBtn"); if (sb) sb.disabled = run; const st = $("#stopBtn"); if (st) st.disabled = !run;
  const pr = $("#prog"); if (pr) { pr.hidden = !(s.total > 0 && s.state === "running"); pr.max = s.total || 1; pr.value = Math.max(0, s.n - 1); }
  const sp = $("#stat"); if (sp) sp.textContent = s.state === "running" && s.total ? `វីដេអូ ${s.n}/${s.total}: ${(s.video || "").split(/[\\/]/).pop()}` : s.state === "failed" ? "បរាជ័យ" : s.state === "pilot" ? "Pilot កំពុងរត់…" : "";
  if (s.state === "pilot_ready" && !$("#overlay").dataset.pilot) showPilot(s.pilot);
  if (s.state === "done" && s.results && s.results.length) showResults(s.results);
  if (s.state === "done" && s.last && s.last.audio && S.waitAudio) { S.waitAudio = false; const a = $("#vplay"); if (a) { a.src = fileUrl(s.last.audio); a.hidden = false; a.play().catch(() => {}); } }
  if (S.reviewWait && s.state === "done" && s.last && !s.busy) { S.reviewWait = false; if (S.reviewReload && !$("#overlay").hidden) S.reviewReload(); }
  if (S.reviewWait && s.state === "failed") S.reviewWait = false;
  const bn = $("#banner"); if (bn) bn.innerHTML = s.after ? `<div class="banner">ចប់ហើយ — ${esc(s.after.action)} ក្នុង ${s.after.seconds} វិនាទី។ <button data-act="cancelAfter">បោះបង់</button></div>` : "";
  if (!run && s.state !== "pilot_ready" && !s.after) { /* keep polling at a calm rate */ }
}
ACT.cancelAfter = async () => { await api("/api/after/cancel", {}); };
function showResults(res) {
  const el = $("#results"); if (!el) return;
  el.innerHTML = `<div class="sec"><h2>លទ្ធផល</h2>${res.map(r => `<div class="res"><b class="${r.status === "done" ? "ok" : r.status === "review" ? "warn" : "bad"}">[${esc(r.status)}]</b> ${esc((r.video || "").split(/[\\/]/).pop())}
    ${r.title ? ` → <b>${esc(r.title)}</b>` : ""}${r.sync ? ` · sync ${r.sync.ok}/${r.sync.lines}` : ""}${r.detail ? `<div class="hint">${esc(r.detail)}</div>` : ""}</div>`).join("")}</div>`;
}
function showPilot(p) {
  const ov = $("#overlay"); ov.dataset.pilot = "1"; ov.hidden = false;
  ov.innerHTML = `<div class="modal"><h2>Pilot ចប់ ${p && p.sync ? "(sync " + esc(p.sync) + ")" : ""}</h2>${p && p.file ? `<video controls src="${fileUrl(p.file)}"></video>` : "<p>គ្មានវីដេអូ</p>"}
    <div class="row"><button class="pri" id="pgo">✓ បន្ត batch</button><button id="pno" class="danger">✗ បោះបង់</button></div></div>`;
  const close = async a => { await api("/api/pilot", {action: a}); delete ov.dataset.pilot; ov.hidden = true; ov.innerHTML = ""; };
  $("#pgo").onclick = () => close("continue"); $("#pno").onclick = () => close("cancel");
}

// ---------------------------------------------------------------- review overlay
async function openReview() {
  const o = S.opts[S.mode]; if (!o.out_dir) return alert("ជ្រើស Folder សិន");
  const ov = $("#overlay"); ov.hidden = false;
  const r = await api("/api/review/list?out=" + encodeURIComponent(o.out_dir));
  ov.innerHTML = `<div class="modal"><div class="row"><h2 style="flex:1;margin:0">ពិនិត្យ / កែបន្ទាត់</h2><button id="rclose">✕</button></div>
    <div class="row"><select id="rsel">${r.items.map(x => `<option value="${esc(x[3])}">[${esc(x[1])}] ${esc(x[0].split(/[\\/]/).pop())}</option>`).join("")}</select>
    <label class="chk"><input type="checkbox" id="ronly" checked> តែបន្ទាត់មានបញ្ហា</label></div>
    <div id="rtab">${r.items.length ? "" : "មិនទាន់មាន script រក្សាទុក — រត់ batch សិន"}</div>
    <div class="row"><button id="rredo" class="pri">↻ កែ + បង្កើតសំឡេងបន្ទាត់ដែលបានកែ</button><button id="rexp">⇪ Export ឡើងវិញ</button><audio id="rplay" controls hidden></audio></div></div>`;
  $("#rclose").onclick = () => { ov.hidden = true; ov.innerHTML = ""; };
  if (!r.items.length) return;
  const load = async () => {
    const d = await api("/api/review/project?work=" + encodeURIComponent($("#rsel").value));
    S.review = {work: $("#rsel").value, cues: d.project.cues, flags: d.flags};
    draw();
  };
  const draw = () => {
    const only = $("#ronly").checked, rows = S.review.cues.map((c, i) => [c, i]).filter(([c, i]) => !only || String(i) in S.review.flags);
    $("#rtab").innerHTML = `<table><tr><th>#</th><th>ម៉ោង</th><th>តួអង្គ</th><th>ដើម</th><th>ខ្មែរ (កែបាន)</th><th>បញ្ហា</th><th></th></tr>` +
      rows.map(([c, i]) => `<tr><td>${i + 1}</td><td>${c.start.toFixed(1)}–${c.end.toFixed(1)}</td><td>${esc(c.speaker || "")}</td><td>${esc(c.text)}</td>
      <td><textarea data-i="${i}">${esc(c.translation)}</textarea></td><td class="warn">${esc(S.review.flags[i] || "")}</td>
      <td>${c.audio ? `<button data-play="${esc(c.audio)}">▶</button>` : ""}</td></tr>`).join("") + `</table>`;
    document.querySelectorAll("[data-play]").forEach(b => b.onclick = () => { const a = $("#rplay"); a.src = fileUrl(b.dataset.play); a.hidden = false; a.play(); });
  };
  const edits = () => { const ch = {}; document.querySelectorAll("#rtab textarea").forEach(t => { const i = +t.dataset.i; if (t.value.trim() !== (S.review.cues[i].translation || "").trim()) ch[i] = t.value.trim(); }); return ch; };
  const job = async (path, extra) => { await api(path, {mode: S.mode, options: collect(), work: S.review.work, ...extra}); S.reviewWait = true; startPoll(); };
  $("#rsel").onchange = load; $("#ronly").onchange = draw; $("#rredo").onclick = () => { const ch = edits(); if (!Object.keys(ch).length) return alert("មិនទាន់មានអ្វីកែ"); job("/api/review/redo", {changes: ch}); };
  $("#rexp").onclick = () => job("/api/review/reexport", {});
  S.reviewReload = load; await load();
}

// ---------------------------------------------------------------- boot
(async () => {
  const s = await api("/api/state");
  S.version = s.version; S.edition = s.edition; $("#ver").textContent = "v" + s.version + (s.edition.edition === "lite" ? " · Lite" : "");
  const et = $("#edtag"); if (!s.edition.premium_ready) { et.hidden = false; et.textContent = "ត្រូវការ Full edition"; }
  S.opts = {normal: s.normal, premium: s.premium}; S.tokens = s.tokens; S.has_key = s.has_key; S.drive = s.drive_connected;
  if (!S.opts.premium.voices) S.opts.premium.voices = [];
  document.querySelectorAll("[data-go]").forEach(b => b.disabled = false);
})().catch(e => { document.body.insertAdjacentHTML("afterbegin", `<div class="banner">${esc(e.message)}</div>`); });


// ---------------------------------------------------------------- update alert
const upd = {info: null};
function showUpdate() {
  const el = $("#update"), i = upd.info;
  if (!i || !i.available || (localStorage.getItem("skipv") === i.latest && !i.mandatory)) { el.hidden = true; return; }
  el.hidden = false;
  el.innerHTML = `<div class="upd ${i.mandatory ? "must" : ""}"><b>${i.mandatory ? "ត្រូវតែធ្វើបច្ចុប្បន្នភាព" : "មានកំណែថ្មី"} v${esc(i.latest)}</b> <span>(ឥឡូវ v${esc(i.current)})</span>
    <button class="pri" id="udl">⬇ ទាញយក + ដំឡើង</button>${i.page ? `<a href="${esc(i.page)}" target="_blank" rel="noopener">មើលព័ត៌មាន</a>` : ""}
    ${i.mandatory ? "" : `<button id="uskip">ពេលក្រោយ</button>`}<span id="ustat" class="hint"></span>${i.notes ? `<div class="notes">${esc(i.notes)}</div>` : ""}</div>`;
  const busy = () => S.st && S.st.busy;
  $("#udl").onclick = async () => {
    if (busy()) return alert("កំពុងមានការងាររត់។ បញ្ឈប់ ឬរង់ចាំចប់សិន ទើបដំឡើង។");
    try { await api("/api/update/download", {}); } catch (e) { return alert(e.message); }
    const t = setInterval(async () => {
      const d = await api("/api/update/status"); const st = $("#ustat"); if (!st) return clearInterval(t);
      if (d.state === "downloading") st.textContent = d.total ? `ទាញយក ${Math.round(d.got * 100 / d.total)}%` : "ទាញយក…";
      if (d.state === "error") { clearInterval(t); st.textContent = "✗ " + d.error; }
      if (d.state === "ready") { clearInterval(t); st.textContent = d.verified ? "✓ ពិនិត្យ SHA-256 ត្រូវ" : "! មិនមាន checksum";
        if (confirm("ទាញយករួច។ ដំឡើងឥឡូវ? កម្មវិធីនឹងបិទ ហើយបើកឡើងវិញដោយខ្លួនឯង។")) { try { await api("/api/update/install", {}); st.textContent = "កំពុងដំឡើង… ទំព័រនេះនឹងបិទ"; } catch (e) { alert(e.message); } } }
    }, 700);
  };
  const sk = $("#uskip"); if (sk) sk.onclick = () => { localStorage.setItem("skipv", i.latest); showUpdate(); };
}
async function checkUpdate(force) {
  try { upd.info = await api("/api/update" + (force ? "?force=1" : "")); } catch (e) { return; }
  showUpdate();
  if (force) { const i = upd.info; alert(!i.configured ? "មិនទាន់កំណត់ប្រភពធ្វើបច្ចុប្បន្នភាព (មើល docs/BUILD_AND_UPDATE.md)" : i.error ? "ពិនិត្យមិនបាន: " + i.error : i.available ? "មានកំណែថ្មី v" + i.latest : "អ្នកមានកំណែចុងក្រោយបំផុត v" + i.current); }
}
$("#chk").onclick = () => checkUpdate(true);
$("#quit").onclick = async () => { if (!confirm("បិទកម្មវិធី MediaStudio?")) return; try { await api("/api/quit", {}); } catch (e) { if (confirm(e.message + "\nបិទដោយបង្ខំ?")) await api("/api/quit", {force: true}); } document.body.innerHTML = "<p style='padding:30px'>MediaStudio ត្រូវបានបិទ។ អ្នកអាចបិទបង្អួចនេះ។</p>"; setTimeout(() => window.close(), 400); };
setTimeout(() => checkUpdate(false), 1200); setInterval(() => checkUpdate(false), 3 * 3600 * 1000);