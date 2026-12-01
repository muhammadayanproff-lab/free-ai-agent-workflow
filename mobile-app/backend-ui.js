// Live backend controls for the Android dashboard.
(function () {
  const $ = (id) => document.getElementById(id);
  function safe(v) { return String(v == null ? "" : v).replace(/[&<>"']/g, c => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[c])); }
  async function call(path, method, body) {
    if (typeof cfg === "undefined" || !cfg.url || !cfg.token) throw new Error("Backend connection is not configured. Open Setup.");
    const response = await fetch(cfg.url + path, {
      method: method || "GET",
      headers: { "Authorization": "Bearer " + cfg.token, "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.error || ("Request failed: " + response.status));
    }
    if ((response.headers.get("content-type") || "").includes("application/json")) return response.json();
    return response;
  }
  function addSection(id, title, subtitle) {
    let el = $(id);
    if (!el) {
      el = document.createElement("div"); el.id = id; el.className = "section";
      const page = id === "liveRuns" || id === "todayCompleted" ? $("home") : id === "customSchedules" ? $("schedules") : $("library");
      page.appendChild(el);
    }
    el.innerHTML = '<div class="head"><div><h3>' + title + '</h3><div class="sub">' + subtitle + '</div></div><button class="btn secondary" onclick="refresh' + (id === "liveRuns" ? "Runs" : id === "customSchedules" ? "Schedules" : "Artifacts") + '()">Refresh</button></div>';
    return el;
  }
  window.prepareCommand = async function () {
    const instruction = $("command").value.trim();
    const agent = $("commandAgent").value;
    if (!instruction) { alert("Agent instruction likho."); return; }
    try {
      await call("/commands", "POST", { agent: agent, instruction: instruction });
      $("commandMsg").textContent = "Instruction accepted. GitHub Actions run is being created.";
      $("command").value = "";
      await window.refreshRuns();
    } catch (e) { $("commandMsg").textContent = e.message; alert(e.message); }
  };
  window.downloadArtifact = async function (id) {
    try {
      const response = await fetch(cfg.url + "/artifacts/" + id + "/download", { headers: { "Authorization": "Bearer " + cfg.token } });
      if (!response.ok) throw new Error("Download failed: " + response.status);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a"); link.href = url; link.download = "workflow-artifact-" + id + ".zip";
      document.body.appendChild(link); link.click(); link.remove(); window.setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (e) { alert(e.message); }
  };
  window.startAgent = async function (key) {
    try { await call("/agents/" + key + "/start", "POST", {}); alert("Workflow start request accepted by backend."); await window.refreshRuns(); }
    catch (e) { alert(e.message); }
  };
  window.stopRun = async function (id) {
    if (!confirm("Stop this workflow run?")) return;
    try { await call("/runs/" + id + "/cancel", "POST", {}); await window.refreshRuns(); }
    catch (e) { alert(e.message); }
  };
  window.viewRunJobs = async function (runId) {
    try {
      const data = await call("/runs/" + runId + "/jobs");
      const jobs = data.jobs || [];
      const summary = jobs.map(job => job.name + " — " + job.status + " / " + (job.conclusion || "running") + " (job " + job.id + ")").join("\n");
      const selected = jobs.find(job => job.status === "completed") || jobs[0];
      if (!selected) { alert("No job details available."); return; }
      const choice = confirm(summary + "\n\nOK = open first job logs; Cancel = close");
      if (!choice) return;
      const response = await fetch(cfg.url + "/jobs/" + selected.id + "/logs", { headers: { "Authorization": "Bearer " + cfg.token } });
      if (!response.ok) throw new Error("Log request failed: " + response.status);
      const logs = await response.text();
      const w = window.open("", "_blank");
      if (w) { const pre = w.document.createElement("pre"); pre.textContent = logs; w.document.body.appendChild(pre); }
      else alert(logs.slice(-5000));
    } catch (e) { alert(e.message); }
  };
  window.refreshRuns = async function () {
    const host = addSection("liveRuns", "Live workflow runs", "Verified status from GitHub Actions");
    try {
      const data = await call("/runs");
      const latestRuns = data.runs || [];
      const runningCount = latestRuns.filter(item => item.status === "in_progress" || item.status === "queued").length;
      const todayKey = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Karachi" }).format(new Date());
      const completedToday = latestRuns.filter(item => item.status === "completed" && item.completed_at &&
        new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Karachi" }).format(new Date(item.completed_at)) === todayKey);
      const stats = document.querySelectorAll("#home .stat b");
      const todayHost = addSection("todayCompleted", "Completed today", "Successful and failed tasks finished today · Pakistan time");
      todayHost.insertAdjacentHTML("beforeend", '<div class="card"><strong>' + completedToday.length + ' workflow runs completed today</strong>' +
        (completedToday.slice(0, 5).map(item => '<p class="sub">' + safe(item.name || item.display_title) + ' · ' + safe(item.conclusion || "completed") + '</p>').join("") || '<p class="sub">No completed workflow runs recorded today yet.</p>') + '</div>');
      if (stats[2]) stats[2].textContent = String(runningCount);
      if (typeof agents !== "undefined") {
        document.querySelectorAll("#agentGrid .agent").forEach(card => {
          const title = card.querySelector("h4") ? card.querySelector("h4").textContent : "";
          const agent = agents.find(a => a[1] === title);
          const state = card.querySelector(".state");
          if (!agent || !state) return;
          const workflowNames = {
            product_discovery: "Pakistan Product Discovery",
            campaign_assets: "Prepare Product Campaign Assets",
            video_upload_watcher: "Watch for Uploaded Campaign Video",
            meta_publisher: "Publish Approved Campaign to Instagram and Facebook"
          };
          const run = latestRuns.find(item => item.name === workflowNames[agent[5]]);
          state.textContent = run ? (run.status === "completed" ? (run.conclusion || "completed") : run.status) : "No recent run";
        });
      }
      host.insertAdjacentHTML("beforeend", (data.runs || []).slice(0, 15).map(r =>
        '<div class="card workflow"><div class="item"><div><strong>' + safe(r.name || r.display_title) +
        '</strong><small>' + safe(r.status) + ' · ' + safe(r.conclusion || "running") + ' · ' +
        safe(new Date(r.created_at).toLocaleString()) + '</small></div>' +
        (r.status === "in_progress" || r.status === "queued" ? '<button class="btn warn" onclick="stopRun(' + Number(r.id) + ')">Stop</button>' :
        '<button class="btn secondary" onclick="viewRunJobs(' + Number(r.id) + ')">Inspect</button>') + '</div></div>'
      ).join("") || '<div class="empty">No workflow runs found.</div>');
    } catch (e) { host.insertAdjacentHTML("beforeend", '<div class="notice">' + safe(e.message) + '</div>'); }
  };
  window.refreshSchedules = async function () {
    const host = addSection("customSchedules", "Custom schedules", "Stored securely in the backend · Pakistan time");
    try {
      const data = await call("/schedules");
      host.insertAdjacentHTML("beforeend", (data.schedules || []).map(s =>
        '<div class="card workflow"><div class="item"><div><strong>' + safe(s.name) + '</strong><small>' +
        safe(s.agent) + ' · ' + safe(s.time) + ' PKT · days ' + safe((s.days || []).join(", ")) +
        '</small></div><div class="actions"><button class="btn secondary" data-edit="' + safe(s.id) + '">Edit</button><button class="btn warn" data-delete="' + safe(s.id) + '">Delete</button></div></div></div>'
      ).join("") || '<div class="empty">No custom schedules have been added.</div>');
      host.querySelectorAll("[data-edit]").forEach(b => b.onclick = () => window.editSchedule(b.dataset.edit));
      host.querySelectorAll("[data-delete]").forEach(b => b.onclick = () => window.deleteSchedule(b.dataset.delete));
    } catch (e) { host.insertAdjacentHTML("beforeend", '<div class="notice">' + safe(e.message) + '</div>'); }
  };
  window.addSchedule = async function () {
    const name = $("newScheduleName").value.trim(), agent = $("newScheduleAgent").value, time = $("newScheduleTime").value;
    const days = Array.from(document.querySelectorAll(".newDay:checked")).map(x => Number(x.value));
    if (!name || !time || !days.length) { alert("Schedule name, time aur kam az kam aik day select karo."); return; }
    try {
      await call("/schedules", "POST", { name, agent, time, days, enabled: true });
      $("newScheduleName").value = ""; document.querySelectorAll(".newDay").forEach(x => x.checked = false);
      await window.refreshSchedules(); alert("Schedule saved.");
    } catch (e) { alert(e.message); }
  };
  window.editSchedule = async function (id) {
    try {
      const data = await call("/schedules");
      const current = (data.schedules || []).find(s => s.id === id);
      if (!current) throw new Error("Schedule not found.");
      const name = prompt("Schedule name:", current.name);
      if (name === null) return;
      const time = prompt("Time in 24-hour format (HH:MM):", current.time);
      if (time === null) return;
      const daysText = prompt("Weekdays as numbers 0-6 (Sun=0, Mon=1 ... Sat=6), comma separated:", (current.days || []).join(","));
      if (daysText === null) return;
      const days = daysText.split(",").map(x => Number(x.trim())).filter(Number.isInteger);
      if (!days.length || days.some(x => x < 0 || x > 6)) throw new Error("Weekdays must be numbers 0-6.");
      const enabledText = prompt("Enabled? Type yes or no:", current.enabled === false ? "no" : "yes");
      if (enabledText === null) return;
      await call("/schedules/" + encodeURIComponent(id), "PUT", { name: name, time: time, days: days, enabled: enabledText.toLowerCase() !== "no" });
      await window.refreshSchedules();
    } catch (e) { alert(e.message); }
  };
  window.deleteSchedule = async function (id) {
    if (!confirm("Delete this schedule?")) return;
    try { await call("/schedules/" + encodeURIComponent(id), "DELETE"); await window.refreshSchedules(); }
    catch (e) { alert(e.message); }
  };
  window.refreshArtifacts = async function () {
    const host = addSection("liveArtifacts", "Saved workflow outputs", "Files generated by completed agents");
    try {
      const data = await call("/artifacts");
      host.insertAdjacentHTML("beforeend", (data.artifacts || []).map(a =>
        '<div class="card workflow"><div class="item"><div><strong>' + safe(a.name) + '</strong><small>' +
        safe(new Date(a.created_at).toLocaleString()) + ' · ' + Math.round((a.size_in_bytes || 0) / 1024) + ' KB</small></div>' +
        '<button class="btn secondary" onclick="downloadArtifact(' + Number(a.id) + ')">Download ZIP</button></div></div>'
      ).join("") || '<div class="empty">No saved artifacts found.</div>');
    } catch (e) { host.insertAdjacentHTML("beforeend", '<div class="notice">' + safe(e.message) + '</div>'); }
  };
  window.refreshBackendViews = async function () {
    await Promise.all([window.refreshRuns(), window.refreshSchedules(), window.refreshArtifacts()]);
  };
  function updateNextRun() {
    const target = $("nextRunValue");
    if (!target) return;
    const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Karachi", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(new Date());
    const p = Object.fromEntries(parts.map(x => [x.type, x.value]));
    const today = Date.UTC(Number(p.year), Number(p.month) - 1, Number(p.day));
    const anchor = Date.UTC(2026, 10, 26);
    const diff = Math.floor((today - anchor) / 86400000);
    let add = ((2 - (diff % 2)) % 2);
    if (add < 0) add += 2;
    if (add === 0 && (Number(p.hour) > 14 || Number(p.hour) === 14)) add = 2;
    const next = new Date(today + add * 86400000);
    const dateLabel = new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" }).format(next);
    target.textContent = dateLabel + " · 2:00 PM Pakistan time";
  }
  document.addEventListener("DOMContentLoaded", function () {
    updateNextRun();
    const search = $("search");
    if (search) search.addEventListener("input", function () {
      document.querySelectorAll("#agentGrid .agent").forEach(card => {
        const show = card.textContent.toLowerCase().includes(search.value.toLowerCase());
        card.style.display = show ? "" : "none";
      });
    });
    const grid = $("agentGrid");
    if (grid && typeof MutationObserver !== "undefined") {
      const bindAgentControls = function () {
        grid.querySelectorAll(".agent").forEach(card => {
          const title = card.querySelector("h4") ? card.querySelector("h4").textContent : "";
          const agent = typeof agents !== "undefined" ? agents.find(a => a[1] === title) : null;
          const button = card.querySelector("button");
          if (button && agent) {
            let label = "Manual start unavailable", disabled = true, action = null;
            if (agent[5] === "meta_publisher") label = "Owner approval required";
            else if (agent[5] === "video_upload_watcher") label = "Upload event triggered";
            else if (agent[5] === "product_discovery" || agent[5] === "campaign_assets") {
              label = "Run containing workflow"; disabled = false;
              action = () => window.startAgent(agent[5]);
            }
            if (button.textContent !== label) button.textContent = label;
            if (button.disabled !== disabled) button.disabled = disabled;
            if (action) button.onclick = action;
          }
        });
      };
      new MutationObserver(bindAgentControls).observe(grid, { childList: true, subtree: true });
      bindAgentControls();
    }
    document.querySelectorAll(".bottom button").forEach(button => button.addEventListener("click", function () {
      if (typeof cfg === 'undefined' || !cfg.token) return;
      if (button.dataset.page === "schedules") window.refreshSchedules();
      if (button.dataset.page === "library") window.refreshArtifacts();
    }));
    if (typeof cfg !== 'undefined' && cfg.token) window.refreshBackendViews();
  });
})();
