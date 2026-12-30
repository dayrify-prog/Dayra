/* The shared page: results come from files beside this page, requests go to the shared database, and a cloud worker does the job. */
(() => {
  const late = (p, ms) => Promise.race([p, new Promise((r) => setTimeout(r, ms, null))]);
  const use = (n, ms = 15000) => late(Promise.resolve().then(() => window.claude?.use(n)).catch(() => null), ms);
  const domain = (u) => { try { const h = new URL(/\/\//.test(u) ? u : `https://${u}`).hostname.replace(/^www\./, "").toLowerCase(); return h.includes(".") ? h : null; } catch { return null; } };
  const slug = (d) => d.replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  const LIVE = ["waiting", "working"], pics = new Map(), files = new Map(), listeners = new Set();
  let clients = [], requests = [], removed = {}, config = {}, order = [];

  const ready = (async () => {
    const db = await use("db", 60000);
    if (!db) throw new Error("الصفحة دي محتاجة تسجيل دخول بحساب Claude. سجل دخولك وافتحها تاني");
    const first = [];
    const watch = (name, set) => first.push(new Promise((ok) => db.collection(name).onSnapshot((s) => { set(s.docs.map((d) => ({ id: d.id, ...d.data() }))); ok(); listeners.forEach((f) => f()); }, () => ok())));
    watch("clients", (l) => { clients = l; });
    watch("requests", (l) => { requests = l.sort((a, b) => String(b.at).localeCompare(String(a.at))); });
    watch("overrides", (l) => { removed = Object.fromEntries(l.map((x) => [x.id, x.status || {}])); });
    watch("config", (l) => { config = l.find((x) => x.id === "app") || {}; });
    await late(Promise.all(first), 12000);
    return db;
  })();
  ready.catch(() => {});

  // the address uses a number for each client; the number holds while the page is open
  const number = (s) => { if (!order.includes(s)) order.push(s); return order.indexOf(s) + 1; };
  const known = (id) => { [...clients].sort((a, b) => a.id < b.id ? -1 : 1).forEach((c) => number(c.id)); return clients.find((c) => c.id === order[id - 1]); };

  // the owner's own click starts the worker now; for everyone else it starts at its next regular time
  async function wake() {
    if (!config.trigger || Date.now() - (wake.at || 0) < 120000) return;
    const [user, mcp] = await Promise.all([use("user"), use("mcp")]);
    if (!mcp || !(await user?.isOwner())) return;
    wake.at = Date.now();
    try { await mcp.callTool("Claude Code Remote", "fire_trigger", { trigger_id: config.trigger }); } catch { wake.at = 0; }
  }
  async function ask(d, now = true) {
    const db = await ready, id = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;
    try { await db.doc(`requests/${id}`).set({ ...d, status: "waiting", at: new Date().toISOString() }); }
    catch { throw new Error("الطلب ماتحفظش. اتأكد إن صاحب الصفحة مديك صلاحية Contributor"); }
    if (now) wake();
    return { ok: true };
  }

  async function client(id) {
    await ready;
    const c = known(id);
    if (!c) throw new Error("العميل مش موجود");
    const key = `${c.id}|${c.updated}`;
    if (!files.has(key)) files.set(key, fetch(`data/${c.id}.json?v=${encodeURIComponent(c.updated || "")}`).then((r) => { if (!r.ok) throw new Error("ملف العميل مافتحش. جرب تاني"); return r.json(); }).catch((e) => { files.delete(key); throw e; }));
    const d = structuredClone(await files.get(key)), off = removed[c.id] || {}, mine = requests.filter((r) => domain(r.url) && slug(domain(r.url)) === c.id);
    d.client.id = id; d.domain = domain(d.client.url);
    d.competitors.forEach((x) => { x.status = off[x.domain.replaceAll(".", "|")] || x.status; });
    const gone = new Set(d.competitors.filter((x) => x.status === "removed").map((x) => x.name));
    d.ads = d.ads.filter((a) => !gone.has(a.comp));
    const job = mine.find((r) => r.status === "working") || mine.find((r) => r.status === "waiting"), last = mine[0];
    d.running = !!job;
    d.failure = !job && last?.status === "failed" ? last.error || "وقف من غير سبب" : null;
    d.progress = job ? { steps: ["discover", "collect", "analyze", "count"], step: job.step || null, detail: job.detail || "", waiting: job.status === "waiting" } : null;
    d.today = new Date().toLocaleDateString("en-CA");
    d.pics.forEach((f) => pictures(f, c.updated));
    return d;
  }

  const loading = new Set(), blank = "data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==";
  function pictures(file, v) {
    if (loading.has(file + v)) return;
    loading.add(file + v);
    fetch(`${file}?v=${encodeURIComponent(v || "")}`).then((r) => r.json()).then((l) => {
      l.forEach((x) => { if (!pics.has(x.p)) pics.set(x.p, URL.createObjectURL(new Blob([Uint8Array.from(atob(x.b), (c) => c.charCodeAt(0))], { type: "image/webp" }))); });
      fill();
    }).catch(() => loading.delete(file + v));
  }
  const fill = () => document.querySelectorAll("img[data-p]").forEach((i) => { const u = pics.get(i.dataset.p); if (u) { i.src = u; i.removeAttribute("data-p"); } });
  new MutationObserver(fill).observe(document.documentElement, { childList: true, subtree: true });

  const POST = {
    "/api/start": async (b) => {
      const d = domain(b.url), links = b.links.filter((x) => x.trim());
      if (!d) throw new Error("اللينك مش مظبوط. اكتبه زي example.com");
      if (links.some((x) => !domain(x))) throw new Error("فيه لينك منافس مش مظبوط");
      if (requests.some((r) => LIVE.includes(r.status) && r.kind === "new" && domain(r.url) === d)) throw new Error("العميل ده في الدور فعلًا");
      return ask({ kind: clients.some((c) => c.id === slug(d)) ? "refresh" : "new", url: d, country: b.country, links: links.map(domain) });
    },
    "/api/auto": (b, d) => ask({ kind: b.only === "analyze" ? "analyze" : "refresh", url: d }),
    "/api/collect": (b, d) => ask({ kind: "refresh", url: d }),
    "/api/enrich": (b, d) => ask({ kind: "refresh", url: d }),
    "/api/competitor": async (b, d, c) => {
      if (b.domain != null) { const add = domain(b.domain); if (!add) throw new Error("لينك المنافس مش مظبوط"); return ask({ kind: "competitor", url: d, add }); }
      const db = await ready, data = await client(b.client), change = {};
      data.competitors.filter((x) => b.approve_all ? x.status === "proposed" : x.id === b.id).forEach((x) => { change[x.domain.replaceAll(".", "|")] = b.approve_all ? "approved" : b.status; });
      try { await db.doc(`overrides/${c.id}`).set({ status: { ...(removed[c.id] || {}), ...change } }); } catch { throw new Error("القرار ماتحفظش. محتاج صلاحية Contributor"); }
      removed[c.id] = { ...(removed[c.id] || {}), ...change };
    },
  };

  window.BACKEND = {
    async api(path, body) {
      await ready;
      const [p, q] = path.split("?");
      if (p === "/api/clients") { known(1); return clients.map((c) => ({ id: number(c.id), name: c.name, url: c.url, ads: c.ads, archived: 0 })).reverse(); }
      if (p === "/api/client" && !body) return client(+new URLSearchParams(q).get("id"));
      const c = body.client && known(body.client);
      return POST[p](body, c && domain(c.url), c);
    },
    src: (p) => pics.has(p) ? pics.get(p) : blank,
    queue: () => requests.filter((r) => LIVE.includes(r.status) || r.status === "failed").slice(0, 12).map((r) => ({ ...r, host: domain(r.url) || "" })),
    automatic: () => !!config.trigger,
    onchange: (f) => listeners.add(f),
    retry: async (id) => { const r = requests.find((x) => x.id === id); await (await ready).doc(`requests/${id}`).update({ status: "waiting", error: "", step: "", detail: "", at: new Date().toISOString() }); if (r) wake(); },
    dismiss: async (id) => (await ready).doc(`requests/${id}`).update({ status: "closed" }),
    paste: (url, competitor, text) => ask({ kind: "paste", url, competitor, platform: "meta", text: text.slice(0, 400000) }, false),
    links: (url, competitor, links) => ask({ kind: "links", url, competitor, platform: "tiktok", links }, false),
    async pictures(url, competitor, platform, list) {
      const assets = await use("assets");
      if (!assets) throw new Error("رفع الصور مش متاح في حسابك هنا. الزق النص أو اللينكات بدلها");
      const ids = [];
      for (const f of list) ids.push((await assets.upload(f)).id);
      return ask({ kind: "files", url, competitor, platform, assets: ids }, false);
    },
    async save(filename, data) {
      const d = await use("downloads");
      if (!d) throw new Error("التنزيل مش متاح هنا");
      await d.save({ filename, data });
    },
  };
})();
