import { DurableObject } from "cloudflare:workers";
const API_VERSION = "2022-11-28";
const REPO = "muhammadayanproff-lab/free-ai-agent-workflow";
const AGENTS = {
  product_discovery: { name: "Pakistan Product Discovery", workflow: "product_discovery.yml", manual: true },
  campaign_assets: { name: "Prepare Product Campaign Assets", workflow: "campaign_assets.yml", manual: true },
  meta_publisher: { name: "Publish Approved Campaign", workflow: "meta_publisher.yml" },
  video_upload_watcher: { name: "Watch Uploaded Campaign Video", workflow: "video_upload_watcher.yml" }
};

function json(data, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" } });
}
function cors(response) {
  const h = new Headers(response.headers);
  h.set("access-control-allow-origin", "*");
  h.set("access-control-allow-methods", "GET,POST,PUT,DELETE,OPTIONS");
  h.set("access-control-allow-headers", "Authorization,Content-Type");
  return new Response(response.body, { status: response.status, headers: h });
}
async function gh(env, path, method = "GET", body) {
  const res = await fetch("https://api.github.com/repos/" + REPO + path, {
    method,
    headers: {
      "Accept": "application/vnd.github+json",
      "Authorization": "Bearer " + env.GITHUB_TOKEN,
      "X-GitHub-Api-Version": API_VERSION,
      "User-Agent": "Free-AI-Agent-Backend",
      ...(body ? { "Content-Type": "application/json" } : {})
    },
    body: body ? JSON.stringify(body) : undefined
  });
  const text = await res.text();
  if (!res.ok) throw new Error("GitHub API " + res.status + ": " + text.slice(0, 500));
  return text ? JSON.parse(text) : {};
}
function validSchedule(s) {
  return s && typeof s.name === "string" && s.name.trim().length > 0 &&
    typeof s.agent === "string" && ["product_discovery", "campaign_assets"].includes(s.agent) &&
    typeof s.time === "string" && /^([01]\d|2[0-3]):[0-5]\d$/.test(s.time) &&
    Array.isArray(s.days) && s.days.length > 0 &&
    s.days.every(d => Number.isInteger(d) && d >= 0 && d <= 6);
}
function localParts(date, timeZone) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone, year: "numeric", month: "2-digit", day: "2-digit",
    weekday: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23"
  }).formatToParts(date);
  const o = Object.fromEntries(parts.map(p => [p.type, p.value]));
  const weekdays = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };
  return { date: o.year + "-" + o.month + "-" + o.day, day: weekdays[o.weekday], time: o.hour + ":" + o.minute };
}
async function dispatchSchedule(env, s) {
  const a = AGENTS[s.agent];
  await gh(env, "/actions/workflows/" + a.workflow + "/dispatches", "POST", { ref: "main" });
}
export class ScheduleStore extends DurableObject {
  constructor(state, env) { super(state, env); this.state = state; this.env = env; }
  async fetch(request) {
    const url = new URL(request.url);
    if (url.pathname === "/__tick" && request.headers.get("x-internal-tick") === "1") {
      await this.due(new Date());
      return json({ ticked: true });
    }
    const schedules = await this.state.storage.get("schedules") || [];
    if (request.method === "GET") return json({ schedules });
    if (request.method === "POST") {
      const s = await request.json();
      if (!validSchedule(s)) return json({ error: "Invalid schedule. Provide name, allowed agent, HH:MM time and weekdays 0-6." }, 400);
      s.id = crypto.randomUUID(); s.timeZone = "Asia/Karachi"; s.enabled = s.enabled !== false;
      schedules.push(s); await this.state.storage.put("schedules", schedules);
      return json({ schedule: s }, 201);
    }
    const id = url.pathname.split("/").pop();
    const i = schedules.findIndex(s => s.id === id);
    if (i < 0) return json({ error: "Schedule not found" }, 404);
    if (request.method === "PUT") {
      const patch = await request.json();
      const next = { ...schedules[i], ...patch, id, timeZone: "Asia/Karachi" };
      if (!validSchedule(next)) return json({ error: "Invalid schedule" }, 400);
      schedules[i] = next; await this.state.storage.put("schedules", schedules);
      return json({ schedule: next });
    }
    if (request.method === "DELETE") {
      schedules.splice(i, 1); await this.state.storage.put("schedules", schedules);
      return json({ deleted: true });
    }
    return json({ error: "Method not allowed" }, 405);
  }
  async alarm() {}
  async due(now) {
    const schedules = await this.state.storage.get("schedules") || [];
    const last = await this.state.storage.get("lastRuns") || {};
    for (const s of schedules) {
      if (!s.enabled) continue;
      const p = localParts(now, s.timeZone || "Asia/Karachi");
      const key = s.id + ":" + p.date;
      if (s.days.includes(p.day) && p.time === s.time && !last[key]) {
        last[key] = true;
        await this.state.storage.put("lastRuns", last);
        try { await dispatchSchedule(this.env, s); }
        catch (e) { delete last[key]; await this.state.storage.put("lastRuns", last); console.error(e); }
      }
    }
  }
}
export default {
  async fetch(request, env) {
    if (request.method === "OPTIONS") return cors(new Response(null, { status: 204 }));
    const supplied = request.headers.get("Authorization") || "";
    if (!env.APP_API_TOKEN || supplied !== "Bearer " + env.APP_API_TOKEN) return cors(json({ error: "Unauthorized" }, 401));
    try {
      const url = new URL(request.url);
      const path = url.pathname.replace(/\/$/, "") || "/";
      if (path === "/health") return cors(json({ ok: true, service: "free-ai-agent-backend" }));
      if (path === "/agents" && request.method === "GET") return cors(json({ agents: AGENTS }));
      if (path === "/commands" && request.method === "POST") {
        const input = await request.json();
        const allowed = {
          product_discovery: "product_discovery.yml",
          campaign_assets: "campaign_assets.yml"
        };
        const workflow = allowed[input.agent];
        const instruction = typeof input.instruction === "string" ? input.instruction.trim() : "";
        if (!workflow) return cors(json({ error: "Only Product Discovery and Campaign Assets accept instructions." }, 400));
        if (!instruction || instruction.length > 1200) return cors(json({ error: "Instruction must be 1-1200 characters." }, 400));
        await gh(env, "/actions/workflows/" + workflow + "/dispatches", "POST", {
          ref: "main",
          inputs: { task_instruction: instruction }
        });
        return cors(json({ accepted: true, agent: input.agent, message: "Instruction accepted and workflow dispatch requested." }, 202));
      }
      if (path === "/runs" && request.method === "GET") {
        const data = await gh(env, "/actions/runs?per_page=30");
        return cors(json({ runs: data.workflow_runs || [] }));
      }
      if (path === "/schedules" || path.startsWith("/schedules/")) {
        const id = env.SCHEDULES.idFromName("main");
        const stub = env.SCHEDULES.get(id);
        return cors(await stub.fetch("https://schedule-store" + path, request));
      }
      const start = path.match(/^\/agents\/([a-z_]+)\/start$/);
      if (start && request.method === "POST") {
        const a = AGENTS[start[1]];
        if (!a) return cors(json({ error: "Unknown agent" }, 404));
        if (!a.manual) return cors(json({ error: "This workflow is event-driven and cannot be started manually. Use its approval or automatic trigger." }, 409));
        await gh(env, "/actions/workflows/" + a.workflow + "/dispatches", "POST", { ref: "main" });
        return cors(json({ started: true, agent: start[1] }, 202));
      }
      const cancel = path.match(/^\/runs\/(\d+)\/cancel$/);
      if (cancel && request.method === "POST") {
        await gh(env, "/actions/runs/" + cancel[1] + "/cancel", "POST");
        return cors(json({ cancelled: true }));
      }
      if (path === "/artifacts" && request.method === "GET") {
        const data = await gh(env, "/actions/artifacts?per_page=50");
        return cors(json({ artifacts: data.artifacts || [] }));
      }
      const artifactDownload = path.match(/^\/artifacts\/(\d+)\/download$/);
      if (artifactDownload && request.method === "GET") {
        const res = await fetch("https://api.github.com/repos/" + REPO + "/actions/artifacts/" + artifactDownload[1] + "/zip", {
          headers: { "Accept": "application/vnd.github+json", "Authorization": "Bearer " + env.GITHUB_TOKEN, "X-GitHub-Api-Version": API_VERSION, "User-Agent": "Free-AI-Agent-Backend" },
          redirect: "follow"
        });
        if (!res.ok) return cors(json({ error: "Artifact download failed: " + res.status }, res.status));
        return cors(new Response(res.body, { status: 200, headers: { "content-type": "application/zip", "content-disposition": "attachment; filename=workflow-artifact-" + artifactDownload[1] + ".zip", "cache-control": "no-store" } }));
      }
      const jobLogs = path.match(/^\/jobs\/(\d+)\/logs$/);
      if (jobLogs && request.method === "GET") {
        const res = await fetch("https://api.github.com/repos/" + REPO + "/actions/jobs/" + jobLogs[1] + "/logs", {
          headers: { "Accept": "application/vnd.github+json", "Authorization": "Bearer " + env.GITHUB_TOKEN, "X-GitHub-Api-Version": API_VERSION, "User-Agent": "Free-AI-Agent-Backend" },
          redirect: "follow"
        });
        if (!res.ok) return cors(json({ error: "Job log retrieval failed: " + res.status }, res.status));
        return cors(new Response(res.body, { status: 200, headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store" } }));
      }
      const runJobs = path.match(/^\/runs\/(\d+)\/jobs$/);
      if (runJobs && request.method === "GET") {
        const data = await gh(env, "/actions/runs/" + runJobs[1] + "/jobs?per_page=50");
        return cors(json({ jobs: data.jobs || [] }));
      }
      return cors(json({ error: "Not found" }, 404));
    } catch (e) {
      return cors(json({ error: e.message || "Backend error" }, 502));
    }
  },
  async scheduled(controller, env) {
    const id = env.SCHEDULES.idFromName("main");
    const stub = env.SCHEDULES.get(id);
    // The durable object checks each schedule against Pakistan local time.
    await stub.fetch("https://schedule-store/__tick", { method: "POST", headers: { "x-internal-tick": "1" } });
  }
};
