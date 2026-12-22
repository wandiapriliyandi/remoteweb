"""Dashboard web untuk kontrol Server Admin dari HP (disajikan di port HTTP server).

Halaman ini yang dibuka aplikasi RemoteWebMonitor HP. Tanpa autentikasi,
sama seperti protokol client yang ada: hanya untuk jaringan lokal (LAN/WiFi).
"""

DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RemoteWebMonitor</title>
<style>
:root{--bg:#0b1220;--panel:#111c30;--panel2:#16233c;--line:#22334f;--text:#e8eef7;--muted:#93a5bd;--sky:#38bdf8;--green:#4ade80;--red:#f87171;--amber:#fbbf24}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;font-size:15px;line-height:1.45}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);padding:14px 16px 10px;z-index:5}
h1{font-size:19px;margin:0;letter-spacing:.2px}
h1 .shield{color:var(--sky)}
.sub{color:var(--muted);font-size:13px;margin-top:2px}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;background:var(--green);margin-right:6px;vertical-align:1px}
.dot.off{background:var(--red)}
main{padding:14px 16px 40px;max-width:760px;margin:0 auto}
h2{font-size:13px;text-transform:uppercase;letter-spacing:1.2px;color:var(--muted);margin:22px 0 10px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:14px;margin-bottom:12px}
.pc-top{display:flex;justify-content:space-between;gap:10px;align-items:center}
.pc-head{width:100%;text-align:left;background:none;border:none;padding:2px 0;min-height:44px;display:flex;justify-content:space-between;align-items:center;gap:10px}
.pc-head .left{display:flex;align-items:center;gap:8px;min-width:0}
.chev{color:var(--sky);font-size:15px;transition:transform .18s ease;flex:none}
.pc-num{flex:none;min-width:26px;height:26px;border-radius:8px;background:var(--panel2);border:1px solid var(--line);color:var(--sky);font-weight:700;font-size:13px;display:inline-flex;align-items:center;justify-content:center}
.card.open .chev{transform:rotate(90deg)}
.pc-body{display:none}
.card.open .pc-body{display:block}
.pc-name{font-weight:700;font-size:16px;word-break:break-word}
.pc-meta{color:var(--muted);font-size:12.5px;white-space:nowrap}
.activity{margin-top:8px;background:var(--panel2);border-radius:10px;padding:10px 12px}
.activity .browser{color:var(--sky);font-size:12.5px;font-weight:600}
.activity .title{margin-top:2px;word-break:break-word}
.activity .url{color:var(--muted);font-size:12.5px;word-break:break-all;margin-top:2px}
.blocked{color:var(--red);font-weight:700;font-size:12.5px;margin-top:6px}
.status-line{color:var(--amber);font-size:12.5px;margin-top:6px}
.row{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
button{appearance:none;border:1px solid var(--line);background:var(--panel2);color:var(--text);border-radius:10px;padding:10px 14px;font-size:14px;font-weight:600;cursor:pointer;min-height:44px}
button:active{transform:translateY(1px)}
button.primary{background:#0369a1;border-color:#0369a1;color:#fff}
button.danger{background:#7f1d1d;border-color:#991b1b;color:#fecaca}
button.warn{background:#713f12;border-color:#854d0e;color:#fde68a}
button:disabled{opacity:.5;cursor:not-allowed}
.empty{border:1px dashed var(--line);border-radius:14px;padding:26px 16px;text-align:center;color:var(--muted)}
.chips{display:flex;flex-wrap:wrap;gap:8px}
.chip{display:inline-flex;align-items:center;gap:8px;background:var(--panel2);border:1px solid var(--line);border-radius:999px;padding:7px 8px 7px 14px;font-weight:600}
.chip button{min-height:32px;padding:2px 10px;border-radius:999px;background:#7f1d1d;border-color:#991b1b;color:#fecaca;font-size:13px}
.addrule{display:flex;gap:8px;margin-top:12px}
.addrule input{flex:1;min-width:0;background:var(--panel);border:1px solid var(--line);border-radius:10px;color:var(--text);padding:11px 12px;font-size:15px}
.addrule input:focus{outline:2px solid var(--sky);outline-offset:1px}
#toast{position:fixed;left:16px;right:16px;bottom:16px;background:#1e293b;border:1px solid var(--line);border-radius:12px;padding:12px 14px;display:none;z-index:9;box-shadow:0 10px 30px rgba(0,0,0,.45)}
#toast.show{display:block}
.note{color:var(--muted);font-size:12.5px;margin-top:8px}
.link-item{display:block;padding:10px 12px;margin-top:8px;background:var(--panel2);border:1px solid var(--line);border-radius:10px;color:var(--text);text-decoration:none}
.link-item:active{border-color:var(--sky)}
.link-item .lt{font-weight:600;word-break:break-word}
.link-item .lu{color:var(--sky);font-size:12.5px;word-break:break-all;margin-top:2px}
textarea,select{width:100%;background:var(--panel2);border:1px solid var(--line);border-radius:10px;color:var(--text);padding:11px 12px;font-size:15px;font-family:inherit}
textarea{min-height:76px;resize:vertical}
textarea:focus,select:focus{outline:2px solid var(--sky);outline-offset:1px}
.banner-form{display:grid;gap:10px}
</style>
</head>
<body>
<header>
  <h1><span class="shield">&#128737;</span> RemoteWebMonitor</h1>
  <div class="sub"><span id="connDot" class="dot off"></span><span id="connText">Menghubungkan ke server PC...</span></div>
</header>
<main>
  <h2>PC Terhubung</h2>
  <div class="row" style="margin:0 0 12px"><button id="btnRefresh" type="button">Muat Ulang Daftar</button></div>
  <div id="clients"><div class="empty">Memuat daftar PC...</div></div>

  <h2>Kirim Pesan Banner</h2>
  <div class="card">
    <form class="banner-form" id="bannerForm">
      <textarea id="bannerText" maxlength="500" placeholder="Tulis pesan yang tampil sebagai banner di layar PC client..." aria-label="Pesan banner"></textarea>
      <select id="bannerTarget" aria-label="Tujuan pesan banner">
        <option value="all">Semua PC client</option>
      </select>
      <button class="primary" type="submit">Kirim Banner</button>
    </form>
    <div class="note">Banner tampil di atas layar PC tujuan, bisa ditutup dari PC itu, hilang sendiri sesudah 60 detik.</div>
  </div>

  <h2>Semua PC</h2>
  <div class="card">
    <div class="row" style="margin-top:0">
      <button class="warn" data-all="update_all">Perbarui Semua Client</button>
      <button data-all="cleanup_all">Bersihkan Sisa Update</button>
      <button class="danger" data-all="power_all_shutdown">Matikan Semua</button>
      <button class="danger" data-all="power_all_restart">Restart Semua</button>
      <button data-all="power_all_cancel">Batalkan Matikan/Restart</button>
    </div>
    <div class="note">Perintah daya berlaku 5 detik setelah dikirim, masih bisa dibatalkan.</div>
  </div>

  <h2>Riwayat</h2>
  <div class="card">
    <div class="row" style="margin-top:0"><button id="btnHistory" type="button">Lihat Riwayat Terakhir</button></div>
    <div id="historyBox" class="note">Ketuk tombol untuk menarik riwayat terakhir langsung dari PC client yang online. Kiriman malam 23.00 tetap jadi cadangan bila client offline.</div>
  </div>

  <h2>Laporan Harian</h2>
  <div class="card">
    <div class="row" style="margin-top:0">
      <input id="reportDate" type="date" style="flex:1;padding:10px;border-radius:10px;border:1px solid var(--line);background:var(--panel2);color:var(--text)">
      <button id="btnReport" type="button" class="primary">Lihat Laporan</button>
    </div>
    <div id="reportBox" class="note">PC online, situs terlarang yang dibuka, dan jam aktif per PC.</div>
  </div>

  <h2>Situs dan Kata Terlarang</h2>
  <div class="card">
    <div id="rules" class="chips"></div>
    <form class="addrule" id="addRuleForm">
      <input id="ruleInput" type="text" placeholder="Contoh: youtube" autocomplete="off" aria-label="Kata kunci atau situs terlarang">
      <button class="primary" type="submit">Tambah</button>
    </form>
    <div class="note">Ini aturan global, bawaan semua PC. Filter khusus diatur di detail tiap PC. Push ke semua membuat semua PC ikut aturan global ini, akses khusus per PC dihapus.</div>
    <div class="row"><button id="btnPushAll" type="button">Push Aturan Global ke Semua Client</button></div>
  </div>
</main>
<div id="toast" role="status"></div>
<script>
"use strict";
var WEB_TOKEN="__WEB_TOKEN__";
function authHeaders(extra){var h=extra||{}; if(WEB_TOKEN) h["X-Web-Token"]=WEB_TOKEN; return h;}
var state = null;
var openClients = {};
function esc(s){return String(s==null?"":s).replace(/[&<>"']/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];});}
function toast(msg){
  var t=document.getElementById("toast"); t.textContent=msg; t.className="show";
  clearTimeout(t._h); t._h=setTimeout(function(){t.className="";},3400);
}
function post(body, doneMsg){
  return fetch("/api/action",{method:"POST",headers:authHeaders({"Content-Type":"application/json"}),body:JSON.stringify(body)})
    .then(function(r){return r.json();})
    .then(function(j){
      if(j.ok){ toast(doneMsg); refresh(); }
      else { toast(j.error||"Perintah gagal dikirim."); }
    })
    .catch(function(){ toast("Tidak terhubung ke server PC."); });
}
function safeUrl(u){
  u=String(u||"").trim();
  if(!u) return "";
  if(u.indexOf("URL: ")===0) u=u.slice(5).trim();
  if(!/^https?:\/\//i.test(u)) u="https://"+u;
  try{ var p=new URL(u); return (p.protocol==="http:"||p.protocol==="https:")?p.href:""; }catch(e){ return ""; }
}
function linkItem(e,label){
  var url=safeUrl(e&&e.url);
  var title=esc((e&&e.title)||url||"Tanpa judul");
  var meta=esc([label,e&&e.browser,e&&e.time].filter(Boolean).join(" \u00B7 "));
  if(!url) return '<div class="link-item"><div class="lt">'+title+'</div><div class="lu">'+meta+' \u00B7 alamat tidak terbaca</div></div>';
  return '<a class="link-item" href="'+esc(url)+'" target="_blank" rel="noopener"><div class="lt">'+title+'</div><div class="lu">'+esc(url)+'</div>'+(meta?'<div class="note">'+meta+'</div>':"")+'</a>';
}
function linksHtml(c){
  if(!c.links_at) return '<div class="note">Link belum diminta. Ketuk Lihat Link Dibuka.</div>';
  var seen={}, html="";
  function add(e,label){
    var url=safeUrl(e&&e.url);
    if(!url) return;
    var key=url.toLowerCase().replace(/\/$/,"");
    if(seen[key]) return;
    seen[key]=1;
    html+=linkItem(e,label);
  }
  add(c.links_current,"Sedang dibuka");
  (c.links_recent||[]).forEach(function(e){ add(e,"Terakhir"); });
  return html||'<div class="note">Tidak ada link terbaca saat diminta.</div>';
}
function clientCard(c,i){
  if(state && state.mode==="cloud"){
    var st="";
    if(c.update_status) st='<div class="status-line">'+esc(c.update_status)+'</div>';
    return '<div class="card'+(openClients[c.client_id]?' open':'')+'">'
      + '<button type="button" class="pc-head" data-toggle="'+esc(c.client_id)+'" aria-expanded="'+(!!openClients[c.client_id])+'"><span class="left"><span class="pc-num">'+(i+1)+'</span><span class="chev">&#9656;</span><span class="pc-name">'+esc(c.hostname)+'</span></span>'
      + '<span class="pc-meta">'+esc(c.ip||c.public_ip||"IP belum ada")+' \u00B7 v'+esc(c.version)+'</span></button>'
      + '<div class="pc-body"><div class="activity"><div class="title">Terhubung ke Cloudflare, menunggu perintah.</div>'
      + '<div class="url">IP lokal: '+esc(c.ip||"-")+(c.public_ip?' \u00B7 IP publik: '+esc(c.public_ip):"")+'</div>'+st+'</div>'
      + '<div style="margin-top:10px"><b>Link yang dibuka</b>'+linksHtml(c)+'</div>'
      + '<div style="margin-top:12px"><b>Filter khusus PC ini</b>'
      + '<div class="note">Aturan global tetap bawaan. Isi akses khusus untuk mengizinkan situs tertentu di PC ini saja, atau blokir tambahan khusus PC ini. Pisahkan dengan koma.</div>'
      + '<div class="note" style="margin-top:6px">Berlaku sekarang: '+esc((c.effective_rules||[]).join(", ")||"-")+'</div>'
      + '<input id="allow-'+esc(c.client_id)+'" placeholder="Akses khusus, mis. youtube" value="'+esc((c.own_allow||[]).join(", "))+'" style="width:100%;box-sizing:border-box;margin-top:8px;padding:10px;border-radius:10px;border:1px solid var(--line);background:var(--panel2);color:var(--text)">'
      + '<input id="block-'+esc(c.client_id)+'" placeholder="Blokir tambahan, mis. detik.com" value="'+esc((c.own_block||[]).join(", "))+'" style="width:100%;box-sizing:border-box;margin-top:8px;padding:10px;border-radius:10px;border:1px solid var(--line);background:var(--panel2);color:var(--text)">'
      + '<div class="row"><button class="primary" data-act="set_client_rules" data-id="'+esc(c.client_id)+'">Simpan Filter PC Ini</button></div></div>'
      + '<div class="row">'
      + '<button class="primary" data-act="request_links" data-id="'+esc(c.client_id)+'">Lihat Link Dibuka</button>'
      + '<button data-act="force_close" data-mode="tab" data-id="'+esc(c.client_id)+'">Tutup Tab</button>'
      + '<button data-act="force_close" data-mode="window" data-id="'+esc(c.client_id)+'">Tutup Jendela</button>'
      + '<button data-act="update_client" data-id="'+esc(c.client_id)+'">Perbarui</button>'
      + '<button data-act="cleanup_client" data-id="'+esc(c.client_id)+'">Bersihkan</button>'
      + '<button class="danger" data-act="power" data-power="shutdown" data-id="'+esc(c.client_id)+'" data-name="'+esc(c.hostname)+'">Matikan</button>'
      + '<button class="danger" data-act="power" data-power="restart" data-id="'+esc(c.client_id)+'" data-name="'+esc(c.hostname)+'">Restart</button>'
      + '<button data-act="power" data-power="cancel" data-id="'+esc(c.client_id)+'">Batalkan</button>'
      + '</div></div></div>';
  }
  var blocked = c.is_last_blocked ? '<div class="blocked">Terakhir diblokir'+(c.last_matched_rule?": "+esc(c.last_matched_rule):"")+'</div>' : "";
  var status = "";
  if(c.update_status) status += '<div class="status-line">Update: '+esc(c.update_status)+'</div>';
  if(c.power_status) status += '<div class="status-line">'+esc(c.power_status)+'</div>';
  return '<div class="card'+(openClients[c.client_id]?' open':'')+'">'
    + '<button type="button" class="pc-head" data-toggle="'+esc(c.client_id)+'" aria-expanded="'+(!!openClients[c.client_id])+'"><span class="left"><span class="pc-num">'+(i+1)+'</span><span class="chev">&#9656;</span><span class="pc-name">'+esc(c.hostname)+'</span></span>'
    + '<span class="pc-meta">'+esc(c.ip)+' &middot; v'+esc(c.version)+'</span></button>'
    + '<div class="pc-body"><div class="activity"><div class="browser">'+esc(c.current_browser||"Tidak aktif")+'</div>'
    + '<div class="title">'+esc(c.current_title||"Belum ada aktivitas")+'</div>'
    + (c.current_url?'<div class="url">'+esc(c.current_url)+'</div>':"")
    + blocked + status + '</div>'
    + '<div class="row">'
    + '<button data-act="force_close" data-mode="tab" data-id="'+esc(c.client_id)+'">Tutup Tab</button>'
    + '<button data-act="force_close" data-mode="window" data-id="'+esc(c.client_id)+'">Tutup Jendela</button>'
    + '<button data-act="update_client" data-id="'+esc(c.client_id)+'">Perbarui</button>'
    + '<button data-act="cleanup_client" data-id="'+esc(c.client_id)+'">Bersihkan</button>'
    + '<button class="danger" data-act="power" data-power="shutdown" data-id="'+esc(c.client_id)+'" data-name="'+esc(c.hostname)+'">Matikan</button>'
    + '<button class="danger" data-act="power" data-power="restart" data-id="'+esc(c.client_id)+'" data-name="'+esc(c.hostname)+'">Restart</button>'
    + '<button data-act="power" data-power="cancel" data-id="'+esc(c.client_id)+'">Batalkan</button>'
    + '</div></div></div>';
}
function render(){
  var dot=document.getElementById("connDot"), txt=document.getElementById("connText");
  if(!state){ dot.className="dot off"; txt.textContent="Tidak terhubung ke server PC. Periksa WiFi yang sama, lalu muat ulang."; return; }
  dot.className="dot";
  txt.textContent = state.mode==="cloud"
    ? "Terhubung ke hub Cloudflare \u00B7 "+state.clients.length+" PC client online"
    : "Terhubung ke server PC v"+state.version+" \u00B7 "+state.clients.length+" PC client online";
  var box=document.getElementById("clients");
  box.innerHTML = state.clients.length ? state.clients.map(clientCard).join("")
    : '<div class="empty">Belum ada PC client yang terhubung.<br>Pastikan ClientAgent berjalan di PC target dan WiFi/LAN-nya sama.</div>';
  var target=document.getElementById("bannerTarget"), prev=target.value;
  target.innerHTML='<option value="all">Semua PC client ('+state.clients.length+')</option>'
    + state.clients.map(function(c,i){return '<option value="'+esc(c.client_id)+'">'+(i+1)+'. '+esc(c.hostname)+(c.ip?' \u00B7 '+esc(c.ip):"")+'</option>';}).join("");
  target.value=[].some.call(target.options,function(o){return o.value===prev;})?prev:"all";
  var rules=document.getElementById("rules");
  rules.innerHTML = state.rules.length ? state.rules.map(function(r){
      return '<span class="chip">'+esc(r)+'<button data-rule="'+esc(r)+'" aria-label="Hapus '+esc(r)+'">Hapus</button></span>';
    }).join("") : '<span class="note">Belum ada aturan.</span>';
}
function refresh(){
  fetch("/api/state",{headers:authHeaders()}).then(function(r){return r.json();})
    .then(function(j){ state=j; render(); })
    .catch(function(){ state=null; render(); });
}
document.addEventListener("click",function(ev){
  var b=ev.target.closest("button"); if(!b) return;
  if(b.dataset.toggle){
    var id0=b.dataset.toggle;
    openClients[id0]=!openClients[id0];
    var card=b.closest(".card");
    if(card) card.classList.toggle("open",!!openClients[id0]);
    b.setAttribute("aria-expanded",String(!!openClients[id0]));
    return;
  }
  if(b.dataset.rule){
    if(confirm('Hapus aturan "'+b.dataset.rule+'" dari semua PC?'))
      post({action:"remove_rule",rule:b.dataset.rule},"Aturan dihapus dan dikirim ke semua PC.");
    return;
  }
  if(b.dataset.all){
    var a=b.dataset.all;
    if(a==="update_all" && confirm("Perbarui semua PC client ke versi server ini?"))
      post({action:"update_all"},"Perintah update dikirim ke semua PC.");
    else if(a==="cleanup_all")
      post({action:"cleanup_all"},"Perintah bersih-bersih dikirim ke semua PC.");
    else if(a.indexOf("power_all_")===0){
      var p=a.replace("power_all_","");
      var label=p==="shutdown"?"Matikan":(p==="restart"?"Restart":"Batalkan matikan/restart");
      if(p==="cancel" || confirm(label+" SEMUA PC client?"))
        post({action:"power_all",power:p},"Perintah "+label.toLowerCase()+" dikirim ke semua PC.");
    }
    return;
  }
  var act=b.dataset.act; if(!act) return;
  var id=b.dataset.id;
  if(act==="set_client_rules"){
    var allow=document.getElementById("allow-"+id).value;
    var block=document.getElementById("block-"+id).value;
    post({action:"set_client_rules",client_id:id,allow:allow,block:block},"Filter khusus PC disimpan.");
  }
  else if(act==="request_links"){
    post({action:"request_links",client_id:id},"Meminta link dari PC...").then(function(){
      setTimeout(refresh,1500); setTimeout(refresh,3500);
    });
  }
  else if(act==="force_close")
    post({action:"force_close",client_id:id,mode:b.dataset.mode},"Perintah tutup dikirim.");
  else if(act==="update_client" && confirm("Perbarui PC ini?"))
    post({action:"update_client",client_id:id},"Perintah update dikirim.");
  else if(act==="cleanup_client")
    post({action:"cleanup_client",client_id:id},"Perintah bersih-bersih dikirim.");
  else if(act==="power"){
    var p2=b.dataset.power;
    if(p2==="cancel") post({action:"power",client_id:id,power:"cancel"},"Pembatalan dikirim.");
    else if(confirm((p2==="shutdown"?"Matikan":"Restart")+" PC "+(b.dataset.name||"ini")+"?"))
      post({action:"power",client_id:id,power:p2},"Perintah dikirim. Berlaku dalam 5 detik.");
  }
});
document.getElementById("addRuleForm").addEventListener("submit",function(ev){
  ev.preventDefault();
  var inp=document.getElementById("ruleInput"), v=inp.value.trim().toLowerCase();
  if(!v) return;
  inp.value="";
  post({action:"add_rule",rule:v},"Aturan ditambah dan dikirim ke semua PC.");
});
document.getElementById("bannerForm").addEventListener("submit",function(ev){
  ev.preventDefault();
  var text=document.getElementById("bannerText").value.trim();
  if(!text){ toast("Tulis dulu pesan bannernya."); return; }
  var target=document.getElementById("bannerTarget").value;
  var body=target==="all"?{action:"banner_all",text:text}:{action:"banner",client_id:target,text:text};
  post(body,target==="all"?"Banner dikirim ke semua PC.":"Banner dikirim.").then(function(){
    document.getElementById("bannerText").value="";
  });
});
document.getElementById("btnRefresh").addEventListener("click",refresh);
document.getElementById("reportDate").value=new Date().toISOString().slice(0,10);
document.getElementById("btnReport").addEventListener("click",function(){
  var box=document.getElementById("reportBox");
  box.textContent="Memuat laporan...";
  fetch("api/report?date="+document.getElementById("reportDate").value,{headers:authHeaders()})
    .then(function(r){return r.json();})
    .then(function(d){
      if(!d.clients||!d.clients.length){box.textContent="Belum ada data client.";return;}
      box.innerHTML=d.clients.map(function(c,i){
        var blocked=c.blocked.length?c.blocked.map(function(b){
          return esc(b.rule)+" x"+b.count+" ("+esc(b.times.join(", "))+")";}).join("<br>"):"tidak ada";
        return "<div style=\"margin-top:10px\"><b>"+(i+1)+". "+esc(c.hostname)+"</b> — "
          +(c.online?"online":"offline")+"<br>Situs terlarang dibuka: "+blocked
          +"<br>Jam aktif: "+(c.active_hours.length?esc(c.active_hours.join(", ")): "-")
          +(c.first_activity?"<br>Aktivitas "+esc(c.first_activity)+" - "+esc(c.last_activity)
            +" ("+c.total_entries+" entri)":"")
          +"</div>";
      }).join("");
    })
    .catch(function(){box.textContent="Gagal memuat laporan.";});
});
document.getElementById("btnPushAll").addEventListener("click",function(){
  if(!confirm("Push aturan global ke semua client? Akses khusus per PC akan dihapus, semua ikut aturan global.")) return;
  post({action:"push_all_rules"},"Aturan global dikirim ke semua client.");
});
document.getElementById("btnHistory").addEventListener("click",function(){
  var box=document.getElementById("historyBox");
  box.textContent="Menarik riwayat langsung dari PC client...";
  function showHistory(){
    fetch("/api/history",{headers:authHeaders()}).then(function(r){return r.json();}).then(function(j){
      var live=j.live||[], batches=j.batches||[], html="";
      function section(title,b){
        var h='<div style="margin-top:12px"><b>'+esc(b.hostname||b.client_id)+'</b> <span class="note">'+esc(title)+" \u00B7 "+esc(b.received_at||"")+'</span></div>';
        var entries=(b.entries||[]).slice(-50).reverse();
        if(!entries.length) h+='<div class="note">Tidak ada entri riwayat.</div>';
        entries.forEach(function(e){
          var url=safeUrl(e.url);
          h+='<div class="note">'+esc(e.time||"")+" \u00B7 "+esc(e.browser||"")+" \u00B7 "
            +(url?'<a href="'+esc(url)+'" target="_blank" rel="noopener" style="color:var(--sky)">'+esc(e.title||url)+'</a>':esc(e.title||e.raw||""))
            +(e.blocked?' <span class="blocked">DIBLOKIR</span>':"")+"</div>";
        });
        return h;
      }
      live.forEach(function(b){ html+=section("langsung dari client",b); });
      batches.slice().reverse().forEach(function(b){ html+=section("cadangan kiriman malam",b); });
      box.innerHTML=html||"Belum ada riwayat dari PC client.";
    }).catch(function(){ box.textContent="Riwayat tidak tersedia di jalur ini."; });
  }
  post({action:"request_history"},"Menarik riwayat dari PC client...").then(function(){
    setTimeout(showHistory,1800);
  }).catch(showHistory);
});
refresh();
// Tanpa polling berkala: daftar dimuat saat dibuka, sesudah perintah, atau tombol Muat Ulang.
</script>
</body>
</html>
"""
