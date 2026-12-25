// RemoteWebMonitor Hub di Cloudflare: tiap PC client konek langsung ke sini
// lewat WebSocket, HP mengontrol lewat dashboard/API yang sama.
// Autentikasi: client wajib token client, HP/admin wajib token admin.
import { DASHBOARD_HTML } from "./dashboard.js";

const DEFAULT_RULES = ["youtube","facebook","instagram","tiktok","twitter","roblox","judi","slot"];

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), {
    status, headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });
}
function tokenOk(given, expected) {
  if (!given || !expected || given.length !== expected.length) return false;
  let diff = 0;
  for (let i = 0; i < given.length; i++) diff |= given.charCodeAt(i) ^ expected.charCodeAt(i);
  return diff === 0;
}
function dedupeEntries(entries) {
  const seen = new Set();
  return entries.filter((e) => {
    const key = `${e.time || ""}|${e.title || ""}|${String(e.url || "").toLowerCase()}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function msg(type, payload) {
  return JSON.stringify({ id: crypto.randomUUID(), type, payload: payload || {} });
}

export class Hub {
  constructor(state, env) {
    this.state = state;
    this.env = env;
  }
  async rules() {
    return (await this.state.storage.get("rules")) || DEFAULT_RULES.slice();
  }
  async clientRulesMap() {
    return (await this.state.storage.get("client_rules")) || {};
  }
  async effectiveRules(clientId, baseClientId) {
    const global = await this.rules();
    const map = await this.clientRulesMap();
    // Filter khusus diatur per PC (base_client_id); sesi user mewarisinya.
    // Entri lama per client_id sesi tetap dihormati bila ada.
    const own = map[clientId] || (baseClientId ? map[baseClientId] : null) || {};
    const allow = new Set(own.allow || []);
    const out = global.filter((r) => !allow.has(r));
    for (const r of own.block || []) if (!out.includes(r)) out.push(r);
    return out;
  }
  async pushRules(clientId, baseClientId) {
    const rules = await this.effectiveRules(clientId, baseClientId);
    this.sendTo(clientId, msg("UPDATE_RULES", { rules }));
    return rules;
  }
  async clientsMap() {
    return (await this.state.storage.get("clients")) || {};
  }
  onlineIds() {
    const ids = new Set();
    for (const ws of this.state.getWebSockets()) {
      const att = ws.deserializeAttachment() || {};
      if (att.client_id) ids.add(att.client_id);
    }
    return ids;
  }
  socketFor(clientId) {
    for (const ws of this.state.getWebSockets()) {
      const att = ws.deserializeAttachment() || {};
      if (att.client_id === clientId) return ws;
    }
    return null;
  }
  sendTo(clientId, text) {
    const ws = this.socketFor(clientId);
    if (!ws) return false;
    try { ws.send(text); return true; } catch { return false; }
  }
  broadcast(text) {
    let n = 0;
    for (const ws of this.state.getWebSockets()) {
      try { ws.send(text); n++; } catch {}
    }
    return n;
  }

  async fetch(request) {
    const url = new URL(request.url);
    if (url.pathname === "/client") return this.handleClient(request, url);
    if (url.pathname === "/history" && request.method === "POST") {
      if (!tokenOk(url.searchParams.get("token") || "", this.env.CLIENT_TOKEN)) {
        return json({ ok: false, error: "Token client salah." }, 401);
      }
      const body = await request.text();
      if (!body.trim()) return json({ ok: true, stored: 0 });
      if (body.length > 512 * 1024) return json({ ok: false, error: "History terlalu besar." }, 413);
      const batches = (await this.state.storage.get("history")) || [];
      batches.push({
        client_id: url.searchParams.get("client_id") || "",
        username: url.searchParams.get("username") || "",
        hostname: url.searchParams.get("hostname") || "",
        received_at: new Date().toISOString(),
        entries: body.trim().split("\n").slice(0, 2000).map((line) => {
          try { return JSON.parse(line); } catch { return { raw: line }; }
        }),
      });
      while (batches.length > 30) batches.shift();
      await this.state.storage.put("history", batches);
      return json({ ok: true, stored: batches[batches.length - 1].entries.length });
    }
    // sisanya wilayah admin/HP
    const given = request.headers.get("X-Web-Token") || url.searchParams.get("token") || "";
    if (!tokenOk(given, this.env.ADMIN_TOKEN)) {
      if (url.pathname === "/" || url.pathname === "/index.html") {
        return new Response(LOGIN_HTML, { status: 401, headers: { "Content-Type": "text/html; charset=utf-8" } });
      }
      return json({ ok: false, error: "Kode akses salah atau belum diisi." }, 401);
    }
    if (url.pathname === "/" || url.pathname === "/index.html") {
      const html = DASHBOARD_HTML.replace("__WEB_TOKEN__", given);
      return new Response(html, { headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" } });
    }
    if (url.pathname === "/api/state") return json(await this.webState());
    if (url.pathname === "/api/history") {
      const online = this.onlineIds();
      const clients = await this.clientsMap();
      const live = Object.values(clients)
        .filter((c) => online.has(c.client_id) && c.history_live_at)
        .map((c) => ({ client_id: c.client_id, hostname: c.hostname,
                       received_at: c.history_live_at, entries: c.history_live || [] }));
      return json({ batches: (await this.state.storage.get("history")) || [], live });
    }
    if (url.pathname === "/api/report") {
      const date = (url.searchParams.get("date") || new Date().toISOString().slice(0, 10)).slice(0, 10);
      const online = this.onlineIds();
      const clients = await this.clientsMap();
      const batches = (await this.state.storage.get("history")) || [];
      const report = Object.values(clients).map((c) => {
        let entries = (c.history_live || []).filter((e) => String(e.time || "").startsWith(date));
        for (const b of batches) {
          if (b.client_id === c.client_id) {
            entries = entries.concat((b.entries || []).filter((e) => String(e.time || "").startsWith(date)));
          }
        }
        entries = dedupeEntries(entries).sort((a, b) => String(a.time).localeCompare(String(b.time)));
        const blockedMap = {};
        const hours = new Set();
        for (const e of entries) {
          const h = String(e.time || "").slice(11, 13);
          if (h) hours.add(h);
          if (e.blocked) {
            const key = e.rule || e.url || "?";
            blockedMap[key] = blockedMap[key] || { rule: key, count: 0, times: [] };
            blockedMap[key].count += 1;
            blockedMap[key].times.push(String(e.time || "").slice(11, 16));
          }
        }
        return {
          client_id: c.client_id, username: c.username || "", hostname: c.hostname, online: online.has(c.client_id),
          last_seen: online.has(c.client_id) ? "" : (c.connected_at || ""),
          version: c.version || "", total_entries: entries.length,
          blocked: Object.values(blockedMap).sort((a, b) => b.count - a.count),
          active_hours: [...hours].sort(),
          first_activity: entries.length ? String(entries[0].time).slice(11, 16) : "",
          last_activity: entries.length ? String(entries[entries.length - 1].time).slice(11, 16) : "",
        };
      }).sort((a, b) => String(a.hostname).localeCompare(String(b.hostname)));
      return json({ date, clients: report });
    }
    if (url.pathname === "/api/action" && request.method === "POST") {
      let data = {};
      try { data = await request.json(); } catch { return json({ ok: false, error: "Data perintah tidak terbaca." }, 400); }
      const [ok, error] = await this.handleAction(data);
      return json({ ok, error }, ok ? 200 : 400);
    }
    return json({ ok: false, error: "Tidak ditemukan." }, 404);
  }

  handleClient(request, url) {
    if (request.headers.get("Upgrade") !== "websocket") return json({ ok: false, error: "WebSocket saja." }, 426);
    if (!tokenOk(url.searchParams.get("token") || "", this.env.CLIENT_TOKEN)) {
      return json({ ok: false, error: "Token client salah." }, 401);
    }
    const pair = new WebSocketPair();
    pair[1].serializeAttachment({ public_ip: request.headers.get("CF-Connecting-IP") || "" });
    this.state.acceptWebSocket(pair[1]);
    return new Response(null, { status: 101, webSocket: pair[0] });
  }

  async webSocketMessage(ws, raw) {
    let m = {};
    try { m = JSON.parse(raw); } catch { return; }
    const type = m.type, payload = m.payload || {};
    const clients = await this.clientsMap();
    if (type === "REGISTER") {
      const cid = String(payload.client_id || crypto.randomUUID().slice(0, 12));
      const prevAtt = ws.deserializeAttachment() || {};
      ws.serializeAttachment({ client_id: cid, public_ip: prevAtt.public_ip || "" });
      clients[cid] = Object.assign({}, clients[cid], {
        client_id: cid,
        base_client_id: String(payload.base_client_id || cid),
        username: String(payload.username || ""),
        hostname: String(payload.hostname || "Unknown-PC"),
        ip: String(payload.ip || ""),
        public_ip: String(prevAtt.public_ip || ""),
        version: String(payload.version || "1.0.0"),
        connected_at: new Date().toISOString(),
        current_browser: "", current_title: "", current_url: "",
        is_last_blocked: false, last_matched_rule: "", violation_count: 0,
        update_status: "", power_status: "", links_current: null, links_recent: [], links_at: "",
      });
      await this.state.storage.put("clients", clients);
      const rules = await this.effectiveRules(cid, clients[cid].base_client_id);
      ws.send(msg("UPDATE_RULES", { rules }));
      return;
    }
    const att = ws.deserializeAttachment() || {};
    const c = clients[att.client_id];
    if (!c) return;
    if (type === "LINKS_RESULT") {
      c.links_current = payload.current || null;
      c.links_recent = dedupeEntries(Array.isArray(payload.recent) ? payload.recent : []).slice(0, 10);
      c.links_at = new Date().toISOString();
      clients[att.client_id] = c;
      await this.state.storage.put("clients", clients);
      return;
    }
    if (type === "HISTORY_RESULT") {
      c.history_live = dedupeEntries(Array.isArray(payload.entries) ? payload.entries : []).slice(-100);
      c.history_live_at = new Date().toISOString();
      clients[att.client_id] = c;
      await this.state.storage.put("clients", clients);
      return;
    }
    if (type === "URL_ACTIVITY") {
      // Client tidak mengirim status berkala ke Cloudflare; abaikan bila
      // client versi lama masih mengirimnya. Arah hub -> client saja,
      // balasan hanya hasil perintah (update/cleanup) di bawah.
      return;
    } else if (type === "UPDATE_PROGRESS") {
      c.update_status = `${payload.status || ""} (${payload.percent || 0}%)`;
    } else if (type === "CLEANUP_RESULT") {
      c.update_status = `Bersih: ${payload.mei_deleted || 0} folder + ${payload.files_deleted || 0} file terhapus`;
    } else {
      return;
    }
    clients[att.client_id] = c;
    await this.state.storage.put("clients", clients);
  }

  async webState() {
    const online = this.onlineIds();
    const clients = await this.clientsMap();
    return {
      mode: "cloud",
      version: "cloudflare",
      rules: await this.rules(),
      clients: await Promise.all(Object.values(clients)
        .filter((c) => online.has(c.client_id))
        .map(async (c) => { const { history_live, ...rest } = c;
          const rulesMap = await this.clientRulesMap();
          const own = rulesMap[c.client_id] || rulesMap[c.base_client_id] || { block: [], allow: [] };
          return Object.assign({}, rest, { ip: c.ip === "Cloudflare" ? "" : (c.ip || ""),
            own_block: own.block || [], own_allow: own.allow || [],
            effective_rules: await this.effectiveRules(c.client_id, c.base_client_id) }); }))
        .then((list) => list.sort((a, b) => String(a.hostname).localeCompare(String(b.hostname)))),
    };
  }

  async handleAction(data) {
    const action = String(data.action || "");
    const clientId = String(data.client_id || "");
    const power = String(data.power || "");
    const online = this.onlineIds();
    if (action === "force_close") {
      if (!online.has(clientId)) return [false, "PC itu sudah tidak terhubung."];
      this.sendTo(clientId, msg("FORCE_CLOSE", { mode: data.mode === "window" ? "window" : "tab" }));
      return [true, ""];
    }
    if (action === "power" || action === "power_all") {
      if (!["shutdown", "restart", "cancel"].includes(power)) return [false, "Perintah daya tidak dikenal."];
      const text = msg("POWER_ACTION", { action: power, delay: 5, message: `Perintah ${power.toUpperCase()} dari HP.` });
      if (action === "power_all") {
        if (!online.size) return [false, "Belum ada PC client yang terhubung."];
        this.broadcast(text);
        return [true, ""];
      }
      if (!this.sendTo(clientId, text)) return [false, "PC itu sudah tidak terhubung."];
      return [true, ""];
    }
    if (action === "banner" || action === "banner_all") {
      const text = String(data.text || "").trim().slice(0, 500);
      if (!text) return [false, "Pesan bannernya kosong."];
      const bannerMsg = msg("BANNER_MESSAGE", { text });
      if (action === "banner_all") {
        if (!online.size) return [false, "Belum ada PC client yang terhubung."];
        this.broadcast(bannerMsg);
        return [true, ""];
      }
      if (!this.sendTo(clientId, bannerMsg)) return [false, "PC itu sudah tidak terhubung."];
      return [true, ""];
    }
    if (action === "request_links") {
      if (!this.sendTo(clientId, msg("REQUEST_LINKS", {}))) return [false, "PC itu sudah tidak terhubung."];
      return [true, ""];
    }
    if (action === "request_history") {
      if (clientId) {
        if (!this.sendTo(clientId, msg("REQUEST_HISTORY", {}))) return [false, "PC itu sudah tidak terhubung."];
        return [true, ""];
      }
      if (!online.size) return [false, "Belum ada PC client yang terhubung."];
      this.broadcast(msg("REQUEST_HISTORY", {}));
      return [true, ""];
    }
    if (action === "set_client_rules") {
      if (!clientId) return [false, "Pilih PC client dulu."];
      const clean = (v) => [...new Set((Array.isArray(v) ? v : String(v || "").split(","))
        .map((x) => String(x).trim().toLowerCase()).filter(Boolean))].slice(0, 50);
      const map = await this.clientRulesMap();
      map[clientId] = { block: clean(data.block), allow: clean(data.allow) };
      await this.state.storage.put("client_rules", map);
      // clientId dari dashboard = ID PC (base): dorong ke semua sesi user PC itu.
      const allClients = await this.clientsMap();
      for (const c of Object.values(allClients)) {
        if (online.has(c.client_id) && (c.client_id === clientId || c.base_client_id === clientId)) {
          await this.pushRules(c.client_id, c.base_client_id);
        }
      }
      return [true, ""];
    }
    if (action === "push_all_rules") {
      // Push ke semua: semua client ikut aturan global, akses khusus
      // per client dihapus sampai diubah lagi per client sesudahnya.
      await this.state.storage.put("client_rules", {});
      const rules = await this.rules();
      this.broadcast(msg("UPDATE_RULES", { rules }));
      return [true, ""];
    }
    if (action === "add_rule" || action === "remove_rule") {
      const rule = String(data.rule || "").trim().toLowerCase();
      if (!rule) return [false, "Aturannya kosong."];
      let rules = await this.rules();
      if (action === "add_rule") {
        if (rules.includes(rule)) return [false, `Aturan '${rule}' sudah ada.`];
        rules.push(rule);
      } else {
        if (!rules.includes(rule)) return [false, `Aturan '${rule}' tidak ada.`];
        rules = rules.filter((r) => r !== rule);
      }
      await this.state.storage.put("rules", rules);
      const allClients2 = await this.clientsMap();
      for (const id of online) await this.pushRules(id, (allClients2[id] || {}).base_client_id);
      return [true, ""];
    }
    if (action === "update_all" || action === "update_client") {
      const version = String(data.version || "");
      // Versi tujuan: versi client tertinggi yang online, atau yang diminta.
      const clients = await this.clientsMap();
      const versions = Object.values(clients).filter((c) => online.has(c.client_id)).map((c) => c.version).sort();
      const target = version || versions[versions.length - 1] || "";
      if (!target) return [false, "Belum ada PC client yang terhubung."];
      const text = msg("UPDATE_AVAILABLE", {
        version: target,
        download_url: `https://github.com/wandiapriliyandi/remoteweb/releases/download/v${target}/ClientAgent.exe`,
        github_url: `https://github.com/wandiapriliyandi/remoteweb/releases/download/v${target}/ClientAgent.exe`,
        changelog: `Pembaruan fitur versi ${target}`, sha256: "",
      });
      if (action === "update_all") { this.broadcast(text); return [true, ""]; }
      if (!this.sendTo(clientId, text)) return [false, "PC itu sudah tidak terhubung."];
      return [true, ""];
    }
    if (action === "cleanup_all") {
      if (!online.size) return [false, "Belum ada PC client yang terhubung."];
      this.broadcast(msg("CLEANUP_CLIENT"));
      return [true, ""];
    }
    if (action === "cleanup_client") {
      if (!this.sendTo(clientId, msg("CLEANUP_CLIENT"))) return [false, "PC itu sudah tidak terhubung."];
      return [true, ""];
    }
    return [false, "Perintah tidak dikenal."];
  }
}

const LOGIN_HTML = `<!DOCTYPE html><html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>RemoteWebMonitor</title>
<style>:root{color-scheme:light dark;--bg:#f4f1ea;--surface:#fffdf8;--line:rgba(60,50,30,.12);--text:#211d16;--muted:#7a7263;--accent:#c2613f}
@media (prefers-color-scheme:dark){:root{--bg:#171512;--surface:#221f1a;--line:rgba(255,240,214,.12);--text:#f2ece1;--muted:#a89d8a;--accent:#e08a63}}
body{margin:0;background:var(--bg);color:var(--text);font-family:system-ui,sans-serif;padding:28px 18px}
.card{max-width:420px;margin:8vh auto 0;background:var(--surface);border:1px solid var(--line);border-radius:22px;padding:24px;box-shadow:0 10px 30px rgba(60,45,20,.10)}
h2{margin:0 0 6px;font-size:21px}p{color:var(--muted);margin:0}
input{width:100%;box-sizing:border-box;background:var(--bg);border:1px solid var(--line);border-radius:13px;color:var(--text);padding:13px;font-size:16px;margin:16px 0 12px}
button{width:100%;background:var(--accent);border:0;border-radius:999px;color:#fff;padding:14px;font-size:16px;font-weight:700;cursor:pointer}</style></head><body>
<div class="card"><h2>RemoteWebMonitor</h2><p>Masukkan kode akses admin untuk mengontrol PC client.</p>
<form onsubmit="location.href='/?token='+encodeURIComponent(document.getElementById('t').value.trim());return false">
<input id="t" type="password" placeholder="Kode akses admin" autocomplete="current-password">
<button type="submit">Masuk</button></form></div></body></html>`;

export default {
  async fetch(request, env) {
    const id = env.HUB.idFromName("main");
    return env.HUB.get(id).fetch(request);
  },
};
