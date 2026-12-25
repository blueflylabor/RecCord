"use strict";
const $ = id => document.getElementById(id);
const paths = {
  history:"M3 4v6h6M3 10a9 9 0 1 1 1 7M12 7v5l3 2",
  search:"M20.5 20.5 16 16 M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0",
  inbox:"M3 13 6 4h12l3 9v6a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1zM3 13h5l2 3h4l2-3h5",
  star:"m12 2.5 3 6 6.7 1-4.9 4.7 1.2 6.7-6-3.1-6 3.1 1.2-6.7-4.9-4.7 6.7-1z",
  clip:"m21 10-9.5 9.5a6 6 0 0 1-8.5-8.4L12 2.2a4 4 0 0 1 5.6 5.6l-9 9a2 2 0 0 1-2.8-2.9l8-8",
  dm:"M21 12a9 9 0 0 1-13 8l-5 1 1.2-5A9 9 0 1 1 21 12Z",
  group:"M3 21v-2a5 5 0 0 1 5-5h3a5 5 0 0 1 5 5v2M14 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M17 4a4 4 0 0 1 0 7m1 4q4 1 4 6",
  guild:"M10 3 6 21M18 3l-4 18M4 9h17M3 15h17",
  sync:"M20 5v5h-5M4 19v-5h5m11-4A8.3 8.3 0 0 0 5 7m-1 7a8.3 8.3 0 0 0 15 3",
  help:"M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 2.8q-1 .4-1 2.2M12 17v.2",
  plus:"M12 4v16M4 12h16", x:"m6 6 12 12M6 18 18 6", arrow:"M4 12h15m-6-6 6 6-6 6",
  down:"m6 9 6 6 6-6", menu:"M3 6h18M3 12h18M3 18h18",
  download:"M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5", upload:"M12 15V3m-5 5 5-5 5 5M4 15v5h16v-5",
  calendar:"M4 5h16v16H4zM4 10h16M8 3v4m8-4v4",
  sort:"M7 4v16m-4-4 4 4 4-4M12 5h9m-9 5h7m-7 5h4",
  shield:"M12 2q4 3 8 3v7q0 6-8 10-8-4-8-10V5q4 0 8-3Zm-4 10 3 3 5-6",
  book:"M12 6q-4-3-10-1v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14",
  copy:"M9 9h12v12H9zM5 15H3V3h12v2",
  external:"M14 3h7v7m0-7L10 14m0-10H4v16h16v-6"
};
function icon(key) {
  return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + (paths[key] || paths.dm) + '"/></svg>';
}
document.querySelectorAll("[data-icon]").forEach(el => {el.innerHTML = icon(el.dataset.icon);});
function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}
function button(label, cls, task, glyph) {
  const b = el("button", cls);
  if (glyph) b.innerHTML = icon(glyph);
  if (label) b.append(document.createTextNode(label));
  b.onclick = () => Promise.resolve().then(task).catch(fail);
  return b;
}
function control(label, glyph, action) {
  const b = button("", "icon", action, glyph);
  b.title = label;
  b.setAttribute("aria-label", label);
  return b;
}
let toastTimer;
function notify(msg, duration = 3500) {
  const toast = $("toast");
  ($("dialog").open ? $("dialog") : document.body).append(toast);
  toast.textContent = msg;
  toast.hidden = false;
  clearTimeout(toastTimer);
  if (duration) toastTimer = setTimeout(() => toast.hidden = true, duration);
}
function fail(err) { notify(err.message || "操作失败，请重试。", 6000); }
const views = [
  ["total","全部消息","inbox"], ["stars","星标收藏","star"], ["files","含附件","clip"],
  ["guilds","服务器频道","guild"], ["dm","私信","dm"], ["groups","群聊","group"]
];
const state = {demo:false, view:"total", channel:"", asc:false, start:"", end:""};
let overview = {channels:[],counts:{}}, statusInfo, requestId = 0, loaded = 0, lastDate = "", activeModal = "";
async function api(action, data = {}) {
  const headers = {"X-RecCord":document.querySelector('meta[name=session]').content,
    "X-Library":state.demo && action !== "status" ? "demo" : "local"};
  const response = await fetch("/api/" + action, {method:"POST", headers,
    body: data instanceof File ? data : JSON.stringify(data)});
  if (!response.ok) throw new Error((await response.json()).error);
  return action === "export" ? response.blob() : response.json();
}
function toggleMenu(visible) {
  $("sidebar").classList.toggle("open",visible);
  $("shade").hidden = !visible;
}
function select(view, channel = "") {
  state.view = view;
  state.channel = channel;
  toggleMenu(false);
  renderNav();
  search().catch(fail);
}
function clearFilters() {
  $("query").value = $("channelFilter").value = state.start = state.end = "";
  state.channel = "";
  state.view = "total";
  state.asc = false;
}
function renderNav() {
  $("views").replaceChildren(...views.map(([key,label,glyph]) => {
    const b = button(label, !state.channel && state.view === key ? "active" : "", () => select(key), glyph);
    b.append(el("small", "", (overview.counts[key] || 0).toLocaleString()));
    if (key === "guilds") b.classList.add("gap");
    return b;
  }));
  const items = overview.channels.filter(c => [c.name,c.guild,c.id].join(" ").toLowerCase().includes($("channelFilter").value.trim().toLowerCase()));
  $("channels").replaceChildren(...items.map(c => {
    const b = button("",state.channel === c.id ? "active" : "", () => select("total", c.id), c.kind);
    const label = el("div", "label");
    label.append(el("span","",c.name || c.id));
    if (c.guild) label.append(el("em","",c.guild));
    b.title = [c.guild,c.name || c.id].filter(Boolean).join(" / ");
    b.append(label,el("small","",c.count.toLocaleString()));
    return b;
  }));
  if (!items.length) $("channels").append(el("p","",overview.channels.length ? "未找到会话" : "导入后会话会显示在这里"));
  $("findChannel").disabled = !overview.channels.length;
}
async function refresh() {
  const demo = state.demo;
  const data = await api("overview");
  if (state.demo !== demo) return;
  overview = data;
  $("demoBar").hidden = !state.demo;
  $("import").disabled = state.demo;
  $("syncOpen").disabled = state.demo;
  renderNav();
  await search();
}
function query() {
  const q = {view:state.view, channel:state.channel, asc:state.asc, q:$("query").value.trim()};
  if (state.start) q.from = new Date(state.start + "T00:00:00").toISOString();
  if (state.end) {
    const d = new Date(state.end + "T00:00:00");
    d.setDate(d.getDate()+1);
    q.until = d.toISOString();
  }
  return q;
}
function highlight(node, text, key) {
  if (!key) { node.textContent = text; return; }
  const re = new RegExp(key.replace(/[.*+?^$()|[\]\\]/g,"\\$&"), "ig");
  let prev = 0;
  for (const match of text.matchAll(re)) {
    node.append(text.slice(prev,match.index),el("mark","",match[0]));
    prev = match.index + match[0].length;
  }
  node.append(text.slice(prev));
}
function external(url, cls, label, glyph) {
  const link = el("a",cls);
  link.href = url;
  link.target = "_blank";
  link.rel = "noreferrer noopener";
  link.innerHTML = icon(glyph);
  link.title = label;
  link.setAttribute("aria-label", label);
  return link;
}
function renderMessage(item, key) {
  const stamp = new Date(item.sent);
  const day = stamp.toLocaleDateString("zh-CN",{year:"numeric",month:"long",day:"numeric",weekday:"short"});
  if (lastDate !== day) $("feed").append(el("h3","",day));
  lastDate = day;
  const article = el("article"), badge = el("div","badge " + item.kind), entry = el("div","entry");
  badge.innerHTML = icon(item.kind);
  const meta = el("div","meta");
  const name = button("", "", () => select("total",item.channel));
  highlight(name,item.name || item.channel,key);
  meta.append(name);
  if (item.guild) {
    const guild = el("span");
    highlight(guild,item.guild,key);
    meta.append(guild);
  }
  const time = el("time","",stamp.toLocaleTimeString("zh-CN",{hour:"2-digit",minute:"2-digit",hour12:false}));
  time.title = stamp.toLocaleString();
  meta.append(time);
  const body = el("div","body");
  highlight(body,item.body || (item.files.length ? "" : "（无文字消息）"),key);
  entry.append(meta,body);
  for (const file of item.files) {
    let filename = file, href = "";
    try {
      const url = new URL(file);
      if (url.protocol === "https:" && item.source !== "demo") href = url.href;
      filename = decodeURIComponent(url.pathname.split("/").pop()) || "附件";
    } catch {}
    const link = href ? external(href,"file",filename,"clip") : el("span","file");
    link.append(document.createTextNode(filename));
    entry.append(link);
  }
  const controls = el("div","controls");
  if (item.has_history) controls.append(control("查看旧版本","history",async () => {
    const versions = await api("history",{id:item.id});
    const box = modal("旧版本","history");
    box.append(el("p","","下列时间为本地版本被替换的时间。"));
    for (const v of versions) {
      box.append(el("h3","",new Date(v.archived).toLocaleString("zh-CN")),
        el("div","body",[v.body,...v.files].filter(Boolean).join("\n")));
    }
  }));
  controls.append(control("复制内容","copy",async () => {
    await navigator.clipboard.writeText([item.body,...item.files].filter(Boolean).join("\n"));
    notify("已复制到剪贴板");
  }));
  if (item.url) controls.append(external(item.url,"icon","在 Discord 中查看","external"));
  const star = control(item.starred ? "取消星标" : "添加星标","star",async () => {
    star.disabled = true;
    try {
      await api("star",{id:item.id,value:!item.starred});
      if (state.view === "stars") { await refresh(); return; }
      overview.counts.stars += item.starred ? -1 : 1;
      item.starred = !item.starred;
      star.classList.toggle("starred",item.starred);
      star.title = item.starred ? "取消星标" : "添加星标";
      star.setAttribute("aria-label",star.title);
      renderNav();
    } finally { star.disabled = false; }
  });
  star.classList.toggle("starred",!!item.starred);
  controls.append(star);
  article.append(badge,entry,controls);
  $("feed").append(article);
}
async function search(more=false) {
  const id = ++requestId, q = query();
  const data = await api("search",{...q,offset:more ? loaded : 0});
  if (id !== requestId) return;
  if (!more) {
    $("feed").replaceChildren();
    $("scroll").scrollTop = 0;
    loaded = 0;
    lastDate = "";
  }
  const welcome = !overview.counts.total && state.view === "total" && !q.q && !q.from && !q.until;
  $("welcome").hidden = !welcome;
  $("empty").hidden = data.total !== 0 || welcome;
  $("export").disabled = !data.total;
  $("title").textContent = overview.channels.find(c => c.id === state.channel)?.name || state.channel || views.find(v => v[0] === state.view)[1];
  $("count").textContent = data.total.toLocaleString();
  $("orderText").textContent = state.asc ? "最早优先" : "最新优先";
  $("dateText").textContent = q.from || q.until ? "已选日期" : "日期";
  $("date").classList.toggle("chosen",!!(q.from || q.until));
  for (const item of data.items) renderMessage(item,q.q);
  loaded += data.items.length;
  $("more").hidden = loaded >= data.total;
}
function modal(title, type) {
  activeModal = type;
  $("modalTitle").textContent = title;
  $("modalBody").replaceChildren();
  $("dialog").showModal();
  return $("modalBody");
}
function guide() {
  const box = modal("获取 Discord 数据包","guide");
  box.innerHTML = '<ol><li>打开 Discord 桌面版或网页版，进入「用户设置 → 数据与隐私」。</li><li>滚动到「请求你的数据」，选中「消息」并提交申请。可一并勾选「账号」，用于核对账号 ID。</li><li>收到 Discord 邮件后下载 ZIP，无需解压。在这里选择文件，或放入自动导入目录。</li></ol><p>Discord 提示等待时间可能长达 30 天。数据包只含你发出的消息，已删除的消息不在其中。附件仅保存链接，链接可能失效。</p><a href="https://support.discord.com/hc/en-us/articles/360004957991-Your-Discord-Data-Package" target="_blank" rel="noreferrer">查看 Discord 官方说明 ↗</a>';
  if (!state.demo) {
    const row = el("div","row end");
    row.append(button("选择数据包","primary",() => { $("dialog").close(); $("file").click(); },"upload"));
    box.append(row);
  }
}
function dates() {
  const box = modal("按日期筛选","date");
  box.innerHTML = '<div class="row"><label>开始日期<input id="start" type="date"></label><label>结束日期<input id="end" type="date"></label></div><p>按本机时区筛选，包含所选日期。</p>';
  $("start").value = state.start;
  $("end").value = state.end;
  const row = el("div","row end");
  function apply(clear) {
    const start = clear ? "" : $("start").value;
    const end = clear ? "" : $("end").value;
    if (start && end && start>end) return notify("结束日期需晚于或等于开始日期");
    state.start = start;
    state.end = end;
    $("dialog").close();
    return search();
  }
  row.append(button("清除","outline",() => apply(true)),button("应用","primary",() => apply(false)));
  box.append(row);
}
function exportDialog() {
  const box = modal("导出当前结果","export");
  box.append(el("p","", "共 " + $("count").textContent + " 条消息，包含所有分页。导出文件以明文保存，时间为 UTC。附件仅包含链接。"));
  const row = el("div","row end");
  for (const fmt of ["json","md"]) row.append(button(fmt === "md" ? "Markdown" : "JSON",fmt === "md" ? "primary" : "outline", async () => {
    const blob = await api("export",{...query(),format:fmt});
    const link = el("a");
    link.href = URL.createObjectURL(blob);
    link.download = (state.demo ? "RecCord-demo" : "RecCord") + "." + fmt;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href),30000);
    $("dialog").close();
  },"download"));
  box.append(row);
}
function updateEvents() {
  const box = $("events");
  if (!box || activeModal !== "sync") return;
  box.replaceChildren();
  if (statusInfo.activity) box.append(el("p","",statusInfo.activity + "…"));
  if (!statusInfo.events.length) box.append(el("p","","还没有同步记录。"));
  for (const event of statusInfo.events) {
    const row = el("div",event.ok ? "event" : "event error");
    row.append(el("time","",new Date(event.time).toLocaleString("zh-CN")),el("div","",event.action),el("div","",event.detail));
    box.append(row);
  }
}
async function checkStatus() {
  const data = await api("status");
  const changed = statusInfo && data.revision !== statusInfo.revision;
  statusInfo = data;
  $("health").classList.toggle("warn",data.events[0]?.ok === 0);
  $("health").title = data.activity || data.events[0]?.detail || "正在监听本地目录";
  updateEvents();
  if (changed && !state.demo) await refresh();
}
async function syncDialog() {
  await checkStatus();
  toggleMenu(false);
  const box = modal("同步与备份","sync");
  box.append(el("h3","","自动导入"),el("p","","运行期间每 10 秒扫描下列目录。将官方 ZIP 放入即可，原文件会保留。"),
    el("code","",statusInfo.root + "/inbox"));
  box.append(el("h3","","Discord Bot"),el("p","",statusInfo.bot ?
    "每 5 分钟同步 " + statusInfo.bot + " 个已授权服务器中你发出的消息。历史消息分批回填。" :
    "尚未配置。授权后可自动同步服务器内的个人消息，私信和群聊请使用数据包。请退出服务并用 RecCord-Bot.command 启动，详见 README。"));
  box.append(el("h3","","本地备份"),el("p","","数据变更后自动备份，保留最近 7 份。手动备份会一直保留。建议定期复制到另一块磁盘。"),
    el("code","",statusInfo.root + "/backups"));
  for (const code of box.querySelectorAll("code")) {
    const copy = control("复制目录路径","copy",async () => {
      await navigator.clipboard.writeText(code.textContent);
      notify("目录已复制，可在访达按 ⇧ ⌘ G 后粘贴");
    });
    code.prepend(copy);
  }
  const row = el("div","row end");
  for (const [action,label] of [["backup","立即备份"],["sync","立即同步"]]) {
    const b = button(label,action === "sync" ? "primary" : "outline",async () => {
      b.disabled = true;
      try {
        notify((await api(action)).message);
        await checkStatus();
      } finally { b.disabled = false; }
    });
    row.append(b);
  }
  const events = el("div");
  events.id = "events";
  box.append(row,el("h3","","最近记录"),events);
  updateEvents();
}
async function upload(file) {
  if (!file || state.demo) return;
  $("choose").disabled = $("import").disabled = $("preview").disabled = true;
  notify("正在本机读取数据包…",0);
  try {
    const result = await api("import",file);
    clearFilters();
    await refresh();
    notify(result.message);
  } finally {
    $("file").value = "";
    $("choose").disabled = $("import").disabled = $("preview").disabled = false;
  }
}
let timer;
$("query").oninput = () => {
  clearTimeout(timer);
  timer = setTimeout(() => search().catch(fail),180);
};
$("channelFilter").oninput = renderNav;
$("findChannel").onclick = () => {
  $("channelFilter").hidden = !$("channelFilter").hidden;
  $("channelFilter").value = "";
  renderNav();
  $("channelFilter").focus();
};
$("guideOpen").onclick = $("how").onclick = guide;
$("syncOpen").onclick = () => syncDialog().catch(fail);
$("close").onclick = () => $("dialog").close();
$("dialog").onclose = () => {activeModal=""; $("toast").hidden=true;};
$("menu").onclick = () => toggleMenu(true);
$("shade").onclick = () => toggleMenu(false);
$("export").onclick = exportDialog;
$("date").onclick = dates;
$("sort").onclick = () => {state.asc = !state.asc; search().catch(fail);};
$("reset").onclick = () => {clearFilters(); refresh().catch(fail);};
$("more").onclick = () => search(true).catch(fail);
$("choose").onclick = $("import").onclick = () => $("file").click();
$("file").onchange = e => upload(e.target.files[0]).catch(fail);
$("preview").onclick = $("exitDemo").onclick = () => {
  state.demo = !state.demo;
  clearFilters();
  refresh().catch(fail);
};
$("drop").ondragover = e => {e.preventDefault(); $("drop").classList.add("drag");};
$("drop").ondragleave = () => $("drop").classList.remove("drag");
$("drop").ondrop = e => {
  e.preventDefault();
  $("drop").classList.remove("drag");
  if (!$("choose").disabled) upload(e.dataTransfer.files[0]).catch(fail);
};
document.addEventListener("keydown", e => {
  if ($("dialog").open) return;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    $("query").focus();
  } else if (e.key === "Escape") toggleMenu(false);
});
Promise.all([refresh(),checkStatus()]).catch(fail);
setInterval(() => {
  if (!document.hidden) checkStatus().catch(() => {
    $("health").classList.add("warn");
    $("health").title = "与本地服务连接中断";
  });
},4000);
