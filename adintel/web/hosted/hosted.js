/* The public page. It lives in a frame inside the host's page: every call goes to Python as a message and the answer comes back the same way. */
(() => {
  const say = (type, d = {}) => parent.postMessage({ isStreamlitMessage: true, type, ...d }, "*");
  const KEY = "dayra.results", open = new Map(), sent = [];
  let list = [], shared = null, first, busy = false;
  const ready = new Promise((ok) => { first = ok; });
  try { list = JSON.parse(localStorage.getItem(KEY) || "[]").filter((t) => /^[\w-]{12,40}$/.test(t)); } catch { /* this browser keeps nothing: the link still works */ }
  const keep = () => { try { localStorage.setItem(KEY, JSON.stringify(list.filter(Boolean).slice(-60))); } catch { /* same */ } };
  const number = (t) => { let i = list.indexOf(t); if (i < 0) { i = list.push(t) - 1; keep(); } return i + 1; };

  addEventListener("message", (e) => {
    if (e.source !== parent || e.data?.type !== "streamlit:render") return;
    const { reply, share } = e.data.args || {};
    if (reply && open.has(reply.id)) {
      const { ok, no, timer } = open.get(reply.id);
      open.delete(reply.id); clearTimeout(timer); busy = false;
      reply.error ? no(new Error(reply.error)) : ok(reply.data);
      next();
    }
    if (shared == null) { shared = share || ""; if (shared) { const n = number(shared); if (!location.hash.split("/")[1]) location.hash = `#/${n}/insights`; } first(); }
  });
  // one call at a time: the host answers them in order
  function next() { if (!busy && sent.length) { busy = true; say("streamlit:setComponentValue", { value: sent.shift(), dataType: "json" }); } }
  async function call(path, body, token) {
    await ready;
    const id = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    return new Promise((ok, no) => {
      const timer = setTimeout(() => { open.delete(id); busy = false; no(new Error("مفيش رد من السيرفر. حدّث الصفحة وجرب تاني")); next(); }, 120000);
      open.set(id, { ok, no, timer }); sent.push({ id, path, body: body || null, token: token || null }); next();
    });
  }
  say("streamlit:componentReady", { apiVersion: 1 });

  window.BACKEND = {
    embeds: true,
    note: "التحليل بياخد من 15 لـ 40 دقيقة، وتقدر تقفل الصفحة وترجع. كل نتيجة ليها لينك خاص: القايمة دي محفوظة على المتصفح ده بس، فانسخ اللينك لو هتفتحه من جهاز تاني. ماتحطش بيانات سرية هنا.",
    async api(path, body) {
      await ready;
      const [p, q] = path.split("?");
      if (p === "/api/clients") return (await call(p, { tokens: list.filter(Boolean) })).map((c) => ({ ...c, id: number(c.token) })).reverse();
      if (p === "/api/start") { const r = await call(p, body); return { id: number(r.token) }; }
      const id = body ? body.client : +new URLSearchParams(q).get("id"), token = list[id - 1];
      if (!token) throw new Error("النتيجة دي مش محفوظة على المتصفح ده. افتحها من اللينك بتاعها");
      const r = await call(p, body, token);
      if (p === "/api/client") r.client.id = id;
      return r;
    },
    src: (p) => `../../app/static/m/${encodeURI(p)}`,
    async upload(ad, file) {
      if (file.size > 8e6) throw new Error("الصورة أكبر من 8 ميجا");
      const data = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result.split(",")[1]); r.onerror = no; r.readAsDataURL(file); });
      return call("/api/file", { ad, data }, list[+location.hash.split("/")[1] - 1]);
    },
    forget(id) { list[id - 1] = null; keep(); },
    async share(id) {
      let base; try { base = top.location.origin + top.location.pathname; } catch { base = document.referrer.split("?")[0]; }
      const url = `${base.replace(/~\/\+\/?$/, "")}?r=${list[id - 1]}`;
      try { await navigator.clipboard.writeText(url); } catch { prompt("انسخ اللينك", url); }
    },
    save(filename, data) { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([data], { type: "text/csv;charset=utf-8" })); a.download = filename; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); },
  };
})();
