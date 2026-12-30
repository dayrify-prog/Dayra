const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)], app = $("#app"), box = $("#box");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt()};`);
const web = (u) => /^https?:\/\//i.test(u || "") ? u : null;
const host = (u) => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return u; } };
const day = (d) => d ? new Date(d).toLocaleDateString("ar-EG-u-nu-latn", { day: "numeric", month: "short", year: "numeric" }) : null;
const link = (u, t, c = "") => web(u) ? `<a class="${c}" href="${esc(u)}" target="_blank" rel="noopener noreferrer">${t}</a>` : "";
const PLATFORM = { google: "Google", meta: "Meta", tiktok: "TikTok", snapchat: "Snapchat", linkedin: "LinkedIn", pinterest: "Pinterest", x: "X", telegram: "Telegram", chatgpt: "ChatGPT", youtube: "YouTube", other: "منصة تانية" };
const FORMAT = { text: "نص", image: "صورة", video: "فيديو", carousel: "صور متعددة" };
const TYPE = { direct: "مباشر", indirect: "غير مباشر", premium: "بريميوم", budget: "اقتصادي", leader: "قائد السوق", alternative: "حل بديل", added: "إضافتك" };
const COUNTRY = { SA: "السعودية", AE: "الإمارات", KW: "الكويت", QA: "قطر", BH: "البحرين", OM: "عمان", EG: "مصر", JO: "الأردن" };
const DEST = { website: "الموقع", product: "صفحة منتج", whatsapp: "واتساب", call: "مكالمة", form: "فورم", booking: "حجز", map: "خريطة المعرض", message: "رسالة", app: "تطبيق", unknown: "مش واضحة" };
const PART = { similarity: "تشابه المنتج", price: "السعر", location: "المكان", audience: "الجمهور", advertising: "بيعلن دلوقتي" };
const STEP = { discover: "يفهم العميل ويلاقي المنافسين", collect: "يجمع إعلانات المنافسين من Google", analyze: "يحلل الإعلانات ويطلع الـ DNA", count: "يعد نسخ الإعلانات" };
const DNA = {
  hook: ["الخطاف", { question: "سؤال", offer: "عرض", price: "سعر", claim: "وعد", proof: "إثبات", problem: "مشكلة", product: "اسم المنتج", brand: "اسم البراند", none: "مفيش" }],
  visual: ["الصورة", { product: "المنتج", project: "مشروع حقيقي", texture: "ملمس قريب", person: "شخص", before_after: "قبل وبعد", demo: "تجربة", graphic: "تصميم", catalog: "كتالوج", map: "خريطة", text_only: "نص بس", missing: "الصورة ناقصة" }],
  feeling: ["الإحساس", { luxury: "فخامة", trust: "ثقة", urgency: "استعجال", saving: "توفير", nature: "طبيعة", practical: "عملي", joy: "فرحة", fear: "خوف", status: "مكانة", neutral: "محايد" }],
  proof: ["الإثبات", { none: "مفيش", rating: "تقييم", warranty: "ضمان", number: "رقم", certificate: "شهادة", demo: "تجربة", award: "جايزة", testimonial: "رأي عميل", known_project: "مشروع معروف" }],
  language: ["اللغة", { ar: "عربي", en: "إنجليزي", both: "الاتنين", other: "لغة تانية", none: "مفيش كلام" }],
  text: ["كمية الكلام", { low: "قليل", medium: "متوسط", high: "كتير" }] };
const KIND = { dna: "الـ DNA المقترح لعميلك", test: "إعلانات جرّبها الأول", nobody: "محدش بيعملها", everyone: "كله بيعملها", pattern: "نمط كل منافس", gap: "فرص في السوق", risk: "خد بالك" };
const TABS = [["competitors", "المنافسين"], ["ads", "الإعلانات"], ["insights", "التحليل"], ["changes", "التغييرات"], ["report", "التقرير"]];
// the shared online page brings its own data source; without it, the local server answers
// Q is a page whose requests wait for a separate worker; a B without a queue answers like the local server
const B = window.BACKEND, Q = B?.queue ? B : null, src = (p) => B ? `data-p="${esc(p)}" src="${B.src(p)}"` : `src="/media/${esc(p)}"`;
let D = null, poll = null, F = {}, picked = new Set();

async function api(path, body) {
  if (B) return B.api(path, body);
  const r = await fetch(path, body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || "حصلت مشكلة");
  return j;
}
function toast(t) { const e = $("#toast"); e.textContent = t; e.classList.add("on"); clearTimeout(e.t); e.t = setTimeout(() => e.classList.remove("on"), 3500); }
const attempt = (fn) => async (...a) => { try { await fn(...a); } catch (e) { toast(e.message); } };
const load = async (id) => { D = await api(`/api/client?id=${id}`); };
const tabs = (id, on) => { $("#tabs").innerHTML = id ? TABS.map(([k, t]) => `<a href="#/${id}/${k}" ${on === k ? 'aria-current="page"' : ""}>${t}</a>`).join("") + (B?.share ? `<button class="btn line sm" id="share">انسخ لينك النتيجة</button>` : "") : ""; if ($("#share")) $("#share").onclick = attempt(async () => { await B.share(id); toast("اللينك اتنسخ. أي حد معاه اللينك يشوف النتيجة ويعدّل فيها"); }); };

/* ---------- start ---------- */
async function home() {
  tabs();
  const all = await api("/api/clients"), known = all.filter((c) => !c.archived), old = all.filter((c) => c.archived);
  const row = (c) => `<li><a href="#/${c.id}/ads"><span>${esc(c.name)} <span class="soft ltr">${esc(host(c.url))}</span></span><span>${c.ads} إعلان</span></a>${B?.forget ? `<button class="btn line sm" data-forget="${c.id}">شيله من قايمتي</button>` : B ? "" : `<button class="btn line sm" data-c="${c.id}" data-a="${c.archived ? 0 : 1}">${c.archived ? "رجّعه" : "أرشفه"}</button>`}</li>`;
  app.innerHTML = `<section class="start"><h1>شوف منافسين عميلك بيعلنوا إزاي</h1>
    <form><label for="url">لينك موقع العميل</label>
      <div class="field"><input id="url" inputmode="url" autocomplete="url" placeholder="example.com" required><button class="btn">ابدأ</button></div>
      <p class="error" role="alert" hidden></p>
      <label class="inline">البلد <select id="country" class="pick">${Object.entries(COUNTRY).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select></label>
      <details><summary>عندك لينكات منافسين؟ (اختياري)</summary><div class="links">${[1, 2, 3].map((n) => `<input class="text ltrin" inputmode="url" aria-label="لينك منافس ${n}" placeholder="competitor${n}.com">`).join("")}</div></details>
    </form><div id="queue"></div>${B?.note ? `<p class="soft">${B.note}</p>` : ""}
    ${known.length ? `<ul class="known">${known.map(row).join("")}</ul>` : ""}${old.length ? `<details><summary>الأرشيف (${old.length})</summary><ul class="known">${old.map(row).join("")}</ul></details>` : ""}</section>`;
  queue();
  $$("[data-c]").forEach((b) => b.onclick = attempt(async () => { await api("/api/client", { client: +b.dataset.c, archived: b.dataset.a === "1" }); home(); }));
  $$("[data-forget]").forEach((b) => b.onclick = () => { B.forget(+b.dataset.forget); home(); });
  $("form").onsubmit = async (e) => {
    e.preventDefault();
    const err = $(".error"), go = $("form .btn"); err.hidden = true; go.disabled = true;
    try {
      const r = await api("/api/start", { url: $("#url").value, country: $("#country").value, links: $$(".links input").map((i) => i.value) });
      if (Q) { $("form").reset(); return queue(); }
      await load(r.id);
      if (!D.client.profile && !D.running) await api("/api/auto", { client: r.id });
      location.hash = `#/${r.id}/competitors`;
    } catch (x) { err.textContent = x.message; err.hidden = false; } finally { go.disabled = false; }
  };
}

const JOB = { new: "عميل جديد", refresh: "تحديث كامل", analyze: "تحليل", competitor: "منافس جديد", paste: "إعلانات Meta ملزوقة", links: "فيديوهات TikTok", files: "صور إعلانات" };
function queue() {
  const el = $("#queue"), list = Q ? Q.queue() : [];
  if (!el) return;
  el.innerHTML = list.length ? `<section class="work"><h2>الطلبات</h2><ul class="jobs">${list.map((r) => `<li><b class="ltr">${esc(r.host)}</b><span>${JOB[r.kind] || ""}</span><span class="${r.status === "failed" ? "error" : "soft"}">${r.status === "waiting" ? "في الدور" : r.status === "working" ? esc(r.detail || STEP[r.step] || "شغال") : `وقف: ${esc(r.error)}`}</span>${r.status === "failed" ? `<span><button class="btn sm" data-r1="${esc(r.id)}">جرب تاني</button> <button class="btn line sm" data-r0="${esc(r.id)}">شيله</button></span>` : ""}</li>`).join("")}</ul><p class="soft">${B.automatic() ? "تقدر تقفل الصفحة وترجع بعدين. العميل بيظهر تحت لما يخلص." : "الطلبات بتستنى هنا لحد ما صاحب الأداة يفتح محادثة الأداة في Claude ويكتب: شغّل الطلبات."}</p></section>` : "";
  $$("[data-r1]", el).forEach((b) => b.onclick = attempt(() => B.retry(b.dataset.r1)));
  $$("[data-r0]", el).forEach((b) => b.onclick = attempt(() => B.dismiss(b.dataset.r0)));
}

/* ---------- progress of the one-button job ---------- */
function progressBox() {
  const p = D.progress, live = D.running && p && !p.finished;
  if (!live && !D.failure) return "";
  const at = p?.steps.indexOf(p.step) ?? -1;
  return `<section class="work ${D.failure ? "bad" : ""}" role="${D.failure ? "alert" : "status"}"><h2>${D.failure ? "الشغل وقف قبل ما يخلص" : B ? (p.waiting ? "الطلب في الدور" : "الأداة شغالة، وتقدر تقفل الصفحة") : "الأداة شغالة، سيبها مفتوحة"}</h2>
    ${p && at >= 0 ? `<ol>${p.steps.map((x, i) => `<li class="${i < at ? "done" : i === at ? "now" : ""}">${STEP[x]}${i < at ? "، تم" : i === at && live ? `<span class="soft">${esc(p.detail)}</span>` : ""}</li>`).join("")}</ol>` : ""}
    ${D.failure ? `<p class="why">${esc(D.failure)}</p><button class="btn" id="again">كمّل من مكان ما وقف</button>` : ""}</section>`;
}
const auto = (id, body = {}) => attempt(async () => { await api("/api/auto", { client: id, ...body }); await load(id); (VIEWS[location.hash.split("/")[2]] || gallery)(); });
const bindProgress = () => { if ($("#again")) $("#again").onclick = auto(D.client.id); };

/* ---------- competitors ---------- */
const STATUS = { ok: "تم", blocked: "المصدر وقفنا", error: "حصل خطأ" };
const RUN = { collect: "تجميع إعلانات", enrich: "عد النسخ" };
const sells = (p) => ["whatsapp", "call", "form", "booking", "message", "map"].filter((k) => p[k]).map((k) => DEST[k]).concat(p.cart ? ["سلة شراء"] : []);

function runLog(r, open) {
  return `<details ${open ? "open" : ""}><summary>${RUN[r.kind] || "تجميع إعلانات"}، ${day(r.started_at)}${r.finished_at ? "" : "، لسه ماخلصش"}</summary>
    <div class="scroll"><table><thead><tr><th>المصدر</th><th>البحث</th><th>النتيجة</th><th>الإعلانات</th></tr></thead><tbody>${r.log.map((l) => `<tr><td>${esc(PLATFORM[l.platform] || l.platform)}</td><td>${l.target === "enrich" ? "صفحات الإعلانات" : esc(l.target)}</td><td>${STATUS[l.status] || esc(l.status)}${l.status !== "ok" ? `<div class="soft ltr">${esc(l.message)}</div>` : ""}</td><td>${l.ads}${l.truncated ? " (وفيه أكتر)" : ""}</td></tr>`).join("")}</tbody></table></div></details>`;
}

function profile() {
  const p = D.client.profile;
  if (!p) return D.competitors.some((c) => c.score != null) ? "" : `${D.running ? "" : `<div class="notice"><p>العميل ده لسه متحللش. دوس <b>حلل كل حاجة</b>: هيقرا الموقع، ويلاقي المنافسين، ويجمع إعلاناتهم ويحللها.</p></div>`}`;
  const row = [["المجال", p.niche], ["المنتجات", p.products], ["الأسعار", p.prices], ["العروض", p.offers], ["الجمهور", p.audience], ["المكان", p.location], ["إزاي بيشتروا", p.buying], ["نوع النشاط", p.business_type], ["ملاحظة", p.notes]].filter((x) => x[1]);
  return `<details class="profile"><summary>ملف العميل</summary><dl class="facts">${row.map(([a, b]) => `<dt>${a}</dt><dd>${esc(b)}</dd>`).join("")}<dt>عبارات البحث</dt><dd>${D.client.phrases.map(esc).join("، ") || "لسه مفيش"}</dd></dl></details>`;
}

function why(c) {
  if (!c.reason && !c.pages.length) return `<p class="soft">إنت اللي ضفته، فمفيش درجة ولا سبب.</p>`;
  return `<p>${esc(c.reason)}</p>${c.parts ? `<ul class="parts">${Object.entries(D.weights).map(([k, m]) => `<li><span>${PART[k]}</span>${c.parts[k] == null ? '<span class="soft">مش معروف، برا الحساب</span>' : `<meter min="0" max="${m}" value="${c.parts[k]}"></meter><span>${c.parts[k]} من ${m}</span>`}</li>`).join("")}</ul><p class="soft">الدرجة تقدير من تحليل المواقع، مش رقم من مصدر.</p>` : ""}
    ${c.pages.map((p) => `<p>${link(p.url, esc(p.title || p.url))}: ${sells(p).join("، ") || "مالقيناش طريقة شراء واضحة"}${p.prices?.length ? `. أسعار ظاهرة: ${esc(p.prices.slice(0, 4).join("، "))}` : ""}</p>`).join("")}
    <p>الدليل: ${c.evidence.map((u) => link(u, esc(host(u)))).join("، ")}${c.social ? `، ${link(c.social, "السوشيال")}` : ""}</p>`;
}

function competitors() {
  const id = D.client.id, approved = D.competitors.filter((c) => c.status === "approved"), waiting = D.competitors.filter((c) => c.status === "proposed");
  app.innerHTML = `<div class="head"><div><h1>منافسين ${esc(D.client.name)}</h1><p class="soft">${approved.length} معتمدين وهيدخلوا التجميع${waiting.length ? `، و${waiting.length} مستنيين قرارك` : ""}. البلد: ${COUNTRY[D.client.country] || esc(D.client.country)}</p></div>
      <div class="acts">${waiting.length ? `<button class="btn line" id="all">اعتمد الكل</button>` : ""}<button class="btn line" id="collect" ${D.running || !approved.length ? "disabled" : ""}>اجمع إعلانات Google بس</button><button class="btn" id="auto" ${D.running ? "disabled" : ""}>${D.running ? "شغال..." : "حلل كل حاجة"}</button></div></div>
    ${progressBox()}${profile()}
    ${D.competitors.length ? `<div class="scroll"><table class="comps"><thead><tr><th>المنافس</th><th>النوع</th><th>درجة التشابه</th><th>الإعلانات</th><th>دوّر بنفسك</th><th>القرار</th></tr></thead><tbody>
    ${D.competitors.map((c) => `<tr class="${c.status === "removed" ? "off" : ""}"><td><b>${esc(c.name)}</b><br>${link(`https://${c.domain}`, esc(c.domain), "ltr soft")}<details><summary>ليه المنافس ده؟</summary>${why(c)}</details></td><td>${TYPE[c.type] || "غير محدد"}</td><td>${c.score == null ? "مش محسوبة" : `${c.score} (تقدير)`}</td><td>${c.ads}</td>
      <td class="look">${link(c.search.meta, "Meta")} ${link(c.search.tiktok_page || c.search.tiktok, "TikTok")} ${link(c.search.linkedin, "LinkedIn")} ${link(c.search.google, "Google")}</td>
      <td>${c.status === "removed" ? `<button class="btn line sm" data-id="${c.id}" data-s="approved">رجّعه</button>` : `${c.status === "approved" ? "معتمد " : `<button class="btn sm" data-id="${c.id}" data-s="approved">اعتمده</button> `}<button class="btn line sm" data-id="${c.id}" data-s="removed">شيله</button>`}</td></tr>`).join("")}</tbody></table></div>` : ""}
    <form class="addform"><input class="text ltrin" aria-label="لينك منافس جديد" placeholder="competitor.com" required><button class="btn line">ضيف منافس</button></form>
    <section class="ins hand"><h2>Meta وTikTok: دقيقتين لكل منافس</h2><p>Meta بتمنع أي برنامج يسحب إعلاناتها، وTikTok بيرفضه. فإنت بتفتح الصفحة، والأداة بتعمل الباقي: تقرا، وترتب، وتحلل.</p>
      <ol><li>دوس <b>Meta</b> أو <b>TikTok</b> جنب المنافس في الجدول.</li><li>انسخ الصفحة كلها أو خد صور للإعلانات.</li><li>الزقهم مرة واحدة في صفحة الإضافة.</li></ol><a class="btn" href="#/${id}/add">ضيف إعلانات Meta وTikTok</a></section>
    ${D.runs.length ? `<section class="log"><h2>التشغيلات</h2>${D.runs.map((r, i) => runLog(r, i === 0)).join("")}
      <button class="btn line sm" id="enrich" ${D.running ? "disabled" : ""}>عد نسخ 10 إعلانات كمان</button> <span class="soft">بياخد حوالي 5 دقايق، على مهلنا عشان Google مايوقفناش.</span></section>` : ""}`;
  const go = (path, body) => attempt(async () => { await api(path, { client: id, ...body }); await load(id); competitors(); });
  $("#collect").onclick = go("/api/collect");
  $("#auto").onclick = auto(id); bindProgress();
  if ($("#enrich")) $("#enrich").onclick = go("/api/enrich");
  if ($("#all")) $("#all").onclick = go("/api/competitor", { approve_all: true });
  $(".addform").onsubmit = (e) => { e.preventDefault(); go("/api/competitor", { domain: $(".addform input").value })(); };
  $$("[data-s]").forEach((b) => b.onclick = go("/api/competitor", { id: +b.dataset.id, status: b.dataset.s }));
}

/* ---------- ads ---------- */
const byId = (i) => D.ads.find((a) => a.id === i);
const recent = (a) => a.is_active === 1 || (a.is_active == null && a.last_shown && (new Date(D.today) - new Date(a.last_shown)) / 864e5 <= 7);
// Google serves some ads as one finished image: that file is sharper than our capture of it
const pictures = (a) => a.media.some((m) => m.whole) ? a.media.filter((m) => m.whole).slice(0, 1) : ["upload", "screenshot", "preview", "image"].flatMap((k) => a.media.filter((m) => m.kind === k));
const yt = (a) => /[?&]v=([\w-]{11})/.exec(a.video_url || "")?.[1];
const tt = (a) => /tiktok\.com\/@[\w.]+\/video\/(\d+)/.exec(a.video_url || "")?.[1];
const mp4 = (a) => a.media.find((m) => m.kind === "video");
const clean = (t) => (t || "").replace(/[\u2066-\u2069]/g, "").replace(/^(Sponsored|إعلان|[0-9]+:[0-9]+)\n/gm, "");
const SORT = { signal: ["أقوى إشارة", (a) => a.signal?.score ?? -1], days: ["الأطول تشغيلًا", (a) => a.shown_days ?? a.days ?? -1], variations: ["الأكتر نسخًا", (a) => a.variations ?? -1], last: ["الأحدث ظهورًا", (a) => Date.parse(a.last_shown) || 0], first: ["الأحدث بداية", (a) => Date.parse(a.first_shown) || 0] };

function facts(a) {
  const f = [["الزرار", a.cta], ["عدد النسخ", a.variations], ["إعلانات بنفس الفكرة", a.repeats > 1 ? a.repeats : null], ["اللايكات", a.likes], ["ترتيب CTR", a.ctr_rank], ["مستوى الميزانية", a.budget_level]];
  const has = (v) => v != null && v !== "", closed = a.platform === "google" ? ["اللايكات", "ترتيب CTR", "مستوى الميزانية"] : [];
  const none = f.filter((x) => !has(x[1]) && x[0] !== "إعلانات بنفس الفكرة").map((x) => x[0]), left = none.filter((n) => !closed.includes(n));
  return `<dl class="facts">${f.filter((x) => has(x[1])).map((x) => `<dt>${x[0]}</dt><dd>${esc(x[1])}</dd>`).join("")}<dt>اتسجل يوم</dt><dd>${day(a.last_seen)}${a.added_by === "person" ? "، بإيدك" : ""}</dd></dl>
    <p class="missing">${left.length ? `لسه متسجلش: ${left.join("، ")}<br>` : ""}${closed.length ? `المصدر مش بينشره: ${closed.join("، ")}` : ""}</p>`;
}

function life(a, t0, t1) {
  if (!a.days) return '<div class="life soft">مدة التشغيل مش معروفة</div>';
  const at = (d) => (Date.parse(d) - t0) / (t1 - t0 || 1) * 100, end = a.is_active ? D.today : a.last_shown;
  return `<div class="life"><b>${a.days}</b> يوم من أول لآخر ظهور<div class="track" aria-hidden="true"><i data-r="${at(a.first_shown)}" data-w="${at(end) - at(a.first_shown)}"></i></div>
    <div class="dates">من ${day(a.first_shown)} ${a.is_active ? "ولسه شغال" : `لـ ${day(a.last_shown)}`}${a.shown_days && a.shown_days < a.days ? `. ظهر فعليًا حوالي ${a.shown_days} يوم` : ""}</div></div>`;
}

function card(a, t0, t1) {
  const p = pictures(a)[0], o = a.opinion;
  return `<article class="ad"><button class="pic" data-ad="${a.id}" aria-label="افتح إعلان ${esc(a.comp || a.advertiser)}">${p ? `<img loading="lazy" ${src(p.path)} alt="">` : "الصورة مش متاحة"}${yt(a) || tt(a) || mp4(a) ? '<span class="play">شغّل الفيديو</span>' : ""}</button>
    <h2>${esc(clean(a.headline) || a.comp || a.advertiser || "معلن غير محدد")}</h2>
    <p class="meta">${esc(a.comp || a.advertiser)}، ${esc(PLATFORM[a.platform] || a.platform)}، ${FORMAT[a.format] || "نوع غير محدد"}</p>
    ${a.copy ? `<p class="copy">${esc(clean(a.copy))}</p>` : `<p class="copy soft">${p ? "النص جوه الصورة" : "النص مش متاح"}</p>`}
    ${life(a, t0, t1)}${facts(a)}
    ${o ? `<p class="idea"><b>رأي AI:</b> ${esc(o.concept)}. الوجهة: ${DEST[o.destination]}${a.signal ? `. قوة الإشارة ${a.signal.score} من 100` : ""}</p>` : ""}
    <div class="go">${link(a.source_url, "الإعلان الأصلي")}${link(a.landing_url, "صفحة الهبوط") || '<span class="soft">صفحة الهبوط مش متسجلة</span>'}<label class="cmp"><input type="checkbox" data-pick="${a.id}" ${picked.has(a.id) ? "checked" : ""}> قارن</label></div></article>`;
}

function gallery() {
  const id = D.client.id, uniq = (f) => [...new Set(D.ads.map(f).filter(Boolean))];
  const opts = (k, all, list) => `<select data-f="${k}"><option value="">${all}</option>${list.map(([v, t]) => `<option value="${esc(v)}" ${F[k] === String(v) ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>`;
  if (!D.ads.length) {
    app.innerHTML = `<div class="empty"><h1>لسه مفيش إعلانات</h1><p>راجع المنافسين، وبعدين دوس "اجمع إعلانات Google". أو ضيف إعلان شفته بنفسك.</p><a class="btn" href="#/${id}/competitors">افتح المنافسين</a> <a class="btn line" href="#/${id}/add">ضيف إعلان</a></div>`;
    return;
  }
  const outside = D.ads.filter((a) => a.opinion && !a.opinion.relevant).length;
  if (F.field == null) F.field = outside ? "in" : "";
  F.sort ||= D.ads.some((a) => a.opinion) ? "signal" : "days";
  app.innerHTML = `<div class="head"><div><h1>إعلانات منافسين ${esc(D.client.name)}</h1><p class="soft">الأرقام من المصدر نفسه. طول المدة أو قوة الإشارة مش دليل على مبيعات.</p></div>
      <div class="acts">${B ? `<button class="btn line" id="csv">نزّل Excel</button>` : `<a class="btn line" href="/api/export.csv?id=${id}">نزّل Excel</a>`}<a class="btn" href="#/${id}/add">ضيف إعلان</a></div></div>
    <div class="filters">
      <label>المنافس${opts("comp", "الكل", uniq((a) => a.comp).map((x) => [x, x]))}</label>
      <label>المنصة${opts("platform", "الكل", uniq((a) => a.platform).map((x) => [x, PLATFORM[x] || x]))}</label>
      <label>النوع${opts("format", "الكل", uniq((a) => a.format).map((x) => [x, FORMAT[x]]))}</label>
      <label>الزرار${opts("cta", "الكل", uniq((a) => a.cta).map((x) => [x, x]))}</label>
      <label>الوجهة${opts("dest", "الكل", uniq((a) => a.opinion?.destination).map((x) => [x, DEST[x]]))}</label>
      <label>النشاط${opts("active", "الكل", [["1", "شغال أو ظهر آخر 7 أيام"], ["0", "أقدم من كده"]])}</label>
      <label>مدة التشغيل${opts("days", "الكل", [["30", "30 يوم أو أكتر"], ["90", "90 يوم أو أكتر"], ["180", "180 يوم أو أكتر"], ["365", "سنة أو أكتر"]])}</label>
      <label>المجال${opts("field", "الكل", [["in", "في مجال العميل"], ["out", "برا المجال"]])}</label>
      <label>الترتيب<select data-f="sort">${Object.entries(SORT).map(([k, v]) => `<option value="${k}" ${F.sort === k ? "selected" : ""}>${v[0]}</option>`).join("")}</select></label>
      <p class="count" aria-live="polite"></p></div><div class="ads"></div><div class="tray" hidden></div>`;
  if (B) $("#csv").onclick = attempt(() => B.save("ads.csv", sheet()));
  $$("[data-f]").forEach((s) => s.onchange = () => { F[s.dataset.f] = s.value; draw(); });
  draw();
}

// a leading quote stops Excel from running text that looks like a formula
function sheet() {
  const cols = ["comp", "platform", "format", "headline", "copy", "cta", "landing_url", "source_url", "first_shown", "last_shown", "days", "shown_days", "variations", "repeats"], ai = ["concept", "hook", "angle", "offer", "audience", "why", "weakness", "beat"];
  const cell = (v) => { const t = String(v ?? ""); return `"${(/^[=+\-@\t\r]/.test(t) ? "'" + t : t).replaceAll('"', '""')}"`; };
  return "\ufeff" + [[...cols, "signal", ...ai.map((k) => "ai_" + k)], ...D.ads.map((a) => [...cols.map((k) => a[k]), a.signal?.score, ...ai.map((k) => a.opinion?.[k])])].map((l) => l.map(cell).join(",")).join("\r\n");
}

function draw() {
  const list = D.ads.filter((a) => (!F.comp || a.comp === F.comp) && (!F.platform || a.platform === F.platform) && (!F.format || a.format === F.format) && (!F.cta || a.cta === F.cta)
    && (!F.dest || a.opinion?.destination === F.dest) && (!F.field || (a.opinion ? !!a.opinion.relevant : true) === (F.field === "in"))
    && (!F.active || recent(a) === (F.active === "1")) && (!F.days || (a.days ?? 0) >= +F.days)).sort((x, y) => SORT[F.sort][1](y) - SORT[F.sort][1](x));
  $(".count").textContent = `${list.length} من ${D.ads.length} إعلان`;
  cards($(".ads"), list);
  tray();
}

function cards(el, list) {
  const t = D.ads.map((a) => Date.parse(a.first_shown)).filter(Boolean), t0 = Math.min(...t), t1 = Date.parse(D.today);
  el.innerHTML = list.map((a) => card(a, t0, t1)).join("") || `<p class="empty">مفيش إعلانات بالفلاتر دي. جرّب تشيل فلتر.</p>`;
  bars(el); wire(el);
}
const bars = (el) => $$("[data-r]", el).forEach((i) => { i.style.insetInlineStart = i.dataset.r + "%"; i.style.width = i.dataset.w + "%"; });
function wire(el) {
  $$("[data-ad]", el).forEach((b) => b.onclick = () => open([byId(+b.dataset.ad)]));
  $$("[data-pick]", el).forEach((c) => c.onchange = () => {
    if (c.checked && picked.size >= 4) { c.checked = false; return toast("أقصى حاجة 4 إعلانات في المقارنة"); }
    c.checked ? picked.add(+c.dataset.pick) : picked.delete(+c.dataset.pick); tray();
  });
}
function tray() {
  const t = $(".tray"); if (!t) return;
  t.hidden = picked.size < 1;
  t.innerHTML = `<span>${picked.size} في المقارنة</span><button class="btn sm" ${picked.size < 2 ? "disabled" : ""}>قارن</button><button class="btn line sm">فضّي</button>`;
  const [go, clear] = $$("button", t);
  go.onclick = () => open([...picked].map(byId).filter(Boolean));
  clear.onclick = () => { picked.clear(); draw(); };
}

function opinion(a) {
  const o = a.opinion, s = a.signal;
  if (!o) return "";
  const rows = [["الفكرة", o.concept], ["الخطاف", o.hook], ["الزاوية", o.angle], ["العرض", o.offer], ["الجمهور", o.audience], ["الوجهة", DEST[o.destination]], ["ليه ممكن يكون شغال", o.why], ["نقطة الضعف", o.weakness], ["إزاي عميلك يكسبه", o.beat]];
  const names = { days: "أيام الظهور", variations: "عدد النسخ", repeats: "تكرار الفكرة" };
  return `<section class="ai"><h3>رأي AI، مش حقيقة من المصدر</h3><p class="soft">درجة الثقة ${Math.round(o.confidence * 100)}%${o.relevant ? "" : ". الإعلان ده برا مجال العميل"}</p>
    ${o.dna ? `<ul class="dna">${Object.entries(DNA).map(([k, [n, v]]) => `<li><span>${n}</span>${v[o.dna[k]] || ""}</li>`).join("")}${o.dna.colors.length ? `<li><span>الألوان</span>${esc(o.dna.colors.join("، "))}</li>` : ""}</ul>` : ""}
    <dl class="facts">${rows.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
    ${s ? `<p><b>قوة الإشارة ${s.score} من 100</b> = ${Object.entries(s.parts).map(([k, [v, m]]) => `${names[k]} ${v} من ${m}`).join(" + ")}، والمجموع متحول لـ 100${s.parts.variations ? "" : ". عدد النسخ لسه مش معروف فبرا الحساب"}. مش دليل على مبيعات.</p>` : ""}</section>`;
}

function open(list) {
  const one = list.length === 1;
  box.innerHTML = `<div class="big"><div class="bar"><h2>${one ? esc(list[0].comp || list[0].advertiser || "إعلان") : "مقارنة"}</h2><button class="btn line sm" data-close autofocus>اقفل</button></div><div class="${one ? "" : "side"}">${list.map((a) => {
    const v = yt(a), f = mp4(a);
    return `<div>${one ? "" : `<h3>${esc(a.comp || a.advertiser)}</h3>`}${f ? `<video controls src="/media/${esc(f.path)}"></video>` : v && one && (!B || B.embeds) ? `<iframe src="https://www.youtube-nocookie.com/embed/${v}" allow="fullscreen; encrypted-media" referrerpolicy="strict-origin-when-cross-origin" title="فيديو الإعلان"></iframe>` : tt(a) && one && (!B || B.embeds) ? `<iframe class="tall" src="https://www.tiktok.com/player/v1/${tt(a)}?description=1" allow="fullscreen; encrypted-media" title="فيديو TikTok"></iframe>` : ""}${v ? `<p>${link(a.video_url, "افتح الفيديو على YouTube")}</p>` : ""}${Q && tt(a) ? `<p>${link(a.video_url, "افتح الفيديو على TikTok")}</p>` : ""}
      ${pictures(a).slice(0, one ? 9 : 1).map((m) => `<img ${src(m.path)} alt="">`).join("")}${a.headline ? `<p><b>${esc(clean(a.headline))}</b></p>` : ""}${a.copy ? `<p class="copy">${esc(clean(a.copy))}</p>` : ""}
      ${a.text_from === "image" ? '<p class="missing">النص مقروء من الصورة.</p>' : ""}<p>${a.days ? `${a.days} يوم من أول لآخر ظهور` : "المدة مش معروفة"}</p>${facts(a)}<div class="go">${link(a.source_url, "الإعلان الأصلي")}${link(a.landing_url, "صفحة الهبوط")}</div>${opinion(a)}</div>`; }).join("")}</div></div>`;
  $("[data-close]", box).onclick = () => box.close();
  box.showModal();
}
box.onclick = (e) => { if (e.target === box) box.close(); };
box.onclose = () => { box.innerHTML = ""; };

/* ---------- add ads ---------- */
const sha = async (f) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", await f.arrayBuffer()))].map((x) => x.toString(16).padStart(2, "0")).join("");
async function upload(ad, file) {
  if (B) return B.upload(ad, file);
  const u = await fetch(`/api/file?ad=${ad}`, { method: "POST", headers: { "X-Adintel": "1" }, body: file });
  if (!u.ok) throw new Error((await u.json()).error);
}

function bulk(id, live) {
  const zone = $("#zone"), err = $(".bulk .error"), got = $("#got"), base = () => ({ client: id, competitor: $("#bc").value, platform: $("#bp").value });
  const look = () => {
    const c = live.find((x) => x.id === +$("#bc").value), p = $("#bp").value;
    $("#bl").innerHTML = c ? [link(c.search[p], `افتح ${esc(c.name)} في ${PLATFORM[p]}`), p === "tiktok" ? link(c.search.tiktok_page, "حسابه على TikTok") : "", p === "meta" ? link(c.search.facebook_page, "صفحته على Facebook") : ""].join(" ") : "";
  };
  const done = async (n) => { await load(id); zone.value = ""; got.innerHTML = `<div class="notice"><p>اتضاف ${n} إعلان. ضيف كمان، أو خلي الأداة تقراهم وتحللهم.</p><button class="btn sm" id="go">حلل الإعلانات الجديدة</button></div>`; $("#go").onclick = attempt(async () => { await api("/api/auto", { client: id, only: "analyze" }); location.hash = `#/${id}/insights`; }); };
  const safe = (fn) => async (x) => { err.hidden = true; try { await fn(x); } catch (e) { err.textContent = e.message; err.hidden = false; } };
  const comp = () => live.find((x) => x.id === +$("#bc").value)?.domain || null;
  const files = safe(async (list) => { if (Q) { await B.pictures(D.domain, comp(), $("#bp").value, list); return done(list.length); } let n = 0; for (const f of list) { const r = await api("/api/manual", { ...base(), file: await sha(f) }); await upload(r.id, f); n++; } await done(n); });
  const text = safe(async (t) => {
    const videos = [...new Set(t.match(/https:\/\/(?:www\.)?tiktok\.com\/@[\w.]+\/video\/\d+/g) || [])];
    if (videos.length && Q) { await B.links(D.domain, comp(), videos); return done(videos.length); }
    if (videos.length) { for (const url of videos) await api("/api/manual", { ...base(), platform: "tiktok", format: "video", url }); return done(videos.length); }
    if (Q) {   // the worker splits the text; here only count the library numbers
      const n = new Set([...t.matchAll(/^[^\n\d٠-٩]{3,40}[:：]\s*([\d٠-٩]{12,20})\s*$/gm)].map((m) => m[1])).size;
      if (!n) throw new Error("مالقيناش إعلانات في النص. انسخ صفحة مكتبة إعلانات Meta كلها، لازم يكون فيها رقم المكتبة لكل إعلان");
      if (!comp()) throw new Error("اختار المنافس الأول، وبعدها الزق تاني");
      await B.paste(D.domain, comp(), t); return done(n);
    }
    const { ads } = await api("/api/paste", { client: id, text: t, preview: true });
    got.innerHTML = `<h2>لقينا ${ads.length} إعلان. شيل علامة اللي مش بتاع المنافس</h2><ul class="found">${ads.map((a) => `<li><label><input type="checkbox" value="${esc(a.ad_id)}" checked><span><b>${esc(a.advertiser || "معلن غير محدد")}</b>${a.first_shown ? `، من ${day(a.first_shown)}` : ""}<br>${esc((a.copy || a.headline || "من غير نص").slice(0, 140))}</span></label></li>`).join("")}</ul><button class="btn" id="keep">ضيفهم</button>`;
    $("#keep").onclick = safe(async () => { const r = await api("/api/paste", { client: id, competitor: $("#bc").value, text: t, keep: $$(".found input:checked").map((i) => i.value) }); await done(r.saved); });
  });
  $("#bc").onchange = $("#bp").onchange = look;
  zone.onpaste = (e) => { const f = [...e.clipboardData.files]; if (f.length) { e.preventDefault(); files(f); } else setTimeout(() => zone.value.trim() && text(zone.value)); };
  zone.ondragover = (e) => e.preventDefault();
  zone.ondrop = (e) => { if (e.dataTransfer.files.length) { e.preventDefault(); files([...e.dataTransfer.files]); } };
  $("#many").onchange = (e) => files([...e.target.files]);
}

function addAd() {
  const id = D.client.id, live = D.competitors.filter((c) => c.status !== "removed");
  app.innerHTML = `<div class="head"><div><h1>ضيف إعلانات Meta وTikTok</h1><p class="soft">اختار المنافس، افتح إعلاناته، وارجع الزق اللي نسخته هنا.</p></div></div>
    <div class="bulk"><label>المنافس<select id="bc" class="pick"><option value="">مش محدد</option>${live.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("")}</select></label>
      <label>المنصة<select id="bp" class="pick">${Object.entries(PLATFORM).map(([k, v]) => `<option value="${k}">${v}</option>`).join("").replace('value="meta"', 'value="meta" selected')}</select></label><p class="look" id="bl"></p>
      <textarea id="zone" class="text" rows="6" aria-label="الزق هنا" placeholder="الزق هنا (Ctrl+V): صور الإعلانات، أو نص صفحة مكتبة Meta كله، أو لينكات فيديوهات TikTok كل واحد في سطر"></textarea>
      <label class="btn line pickf">اختار صور من الجهاز<input type="file" id="many" multiple accept="image/png,image/jpeg,image/webp,video/mp4"></label><p class="error" role="alert" hidden></p><div id="got"></div></div>
    <details class="onebyone" ${Q ? "hidden" : ""}><summary>أو ضيف إعلان واحد بكل تفاصيله</summary><form class="manual">
      <label>المنافس<select name="competitor" class="pick"><option value="">مش محدد</option>${live.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("")}</select></label>
      <label>المنصة<select name="platform" class="pick">${Object.entries(PLATFORM).map(([k, v]) => `<option value="${k}" ${k === "meta" ? "selected" : ""}>${v}</option>`).join("")}</select></label>
      <p class="wide look" id="look"></p>
      <label class="wide">لينك الإعلان<input name="url" class="text ltrin" inputmode="url" placeholder="https://www.facebook.com/ads/library/?id=..."></label>
      <label class="wide">صورة الإعلان أو الفيديو (PNG أو JPG أو WebP أو MP4)<input name="file" type="file" accept="image/png,image/jpeg,image/webp,video/mp4" class="text"></label>
      <label class="wide">نص الإعلان<textarea name="copy" class="text" rows="4"></textarea></label>
      <label>العنوان<input name="headline" class="text"></label><label>الزرار (CTA)<input name="cta" class="text"></label>
      <label>النوع<select name="format" class="pick"><option value="">مش محدد</option>${Object.entries(FORMAT).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select></label>
      <label>بدأ يوم<input name="first_shown" type="date" max="${D.today}" class="text"></label>
      <label class="wide">صفحة الهبوط<input name="landing_url" class="text ltrin" inputmode="url"></label>
      <label class="check wide"><input type="checkbox" name="active"> مكتوب إنه شغال دلوقتي</label>
      <p class="error wide" role="alert" hidden></p><button class="btn">ضيف الإعلان</button></form></details>`;
  bulk(id, live);
  const f = $(".manual"), look = () => {
    const c = live.find((x) => x.id === +f.competitor.value), u = c?.search[f.platform.value];
    $("#look").innerHTML = u ? link(u, `دوّر على إعلانات ${esc(c.name)} في ${PLATFORM[f.platform.value]}`) : "";
  };
  f.competitor.onchange = f.platform.onchange = look;
  f.onsubmit = async (e) => {
    e.preventDefault();
    const err = $(".error", f), file = f.file.files[0], b = $("button", f); err.hidden = true; b.disabled = true;
    try {
      const d = Object.fromEntries(new FormData(f)); delete d.file;
      if (file) d.file = await sha(file);
      const r = await api("/api/manual", { client: id, ...d, active: f.active.checked });
      if (file) await upload(r.id, file);
      await load(id); toast("الإعلان اتضاف"); addAd();
    } catch (x) { err.textContent = x.message; err.hidden = false; b.disabled = false; }
  };
}

/* ---------- analysis, changes, report ---------- */
const thumbs = (ids) => `<div class="thumbs">${ids.map(byId).filter(Boolean).map((a) => { const p = pictures(a)[0]; return `<button data-ad="${a.id}" title="${esc(clean(a.headline) || a.comp)}">${p ? `<img loading="lazy" ${src(p.path)} alt="${esc(clean(a.headline) || a.comp)}">` : esc(a.comp)}</button>`; }).join("")}</div>`;
const sure = (n) => `<p class="soft">رأي AI، ثقة ${Math.round(n.confidence * 100)}%، مبني على ${n.ads.length} إعلان</p>`;

function mix() {
  const inside = D.ads.filter((a) => a.opinion?.relevant), count = (f) => Object.entries(inside.reduce((m, a) => { const k = f(a); m[k] = (m[k] || 0) + 1; return m; }, {})).sort((x, y) => y[1] - x[1]);
  const bar = (title, rows) => `<div><h3>${title}</h3><ul class="mix">${rows.slice(0, 8).map(([k, n]) => `<li><span>${esc(k)}</span><meter min="0" max="${inside.length}" value="${n}"></meter><span>${n}</span></li>`).join("")}</ul></div>`;
  return inside.length ? `<section class="mixes">${bar("نوع الإعلان", count((a) => FORMAT[a.format] || "غير محدد"))}${bar("الإعلان بيودي فين", count((a) => DEST[a.opinion.destination]))}${bar("الأفكار المتكررة", count((a) => `${a.comp}: ${a.opinion.concept}`))}</section><p class="soft">العدد من ${inside.length} إعلان في مجال العميل. المنافس اللي عنده إعلانات كتير بيأثر على الأرقام دي.</p>` : "";
}

function insightList() {
  return Object.keys(KIND).map((k) => { const l = D.insights.filter((n) => n.kind === k); return l.length ? `<section class="ins"><h2>${KIND[k]}</h2>${l.map((n) => `<article><h3>${esc(n.title)}</h3><p class="body">${esc(n.body)}</p>${sure(n)}${thumbs(n.ads)}</article>`).join("")}</section>` : ""; }).join("");
}

// one row per competitor: the most common value of each DNA part, counted from its own ads
function dnaTable() {
  const inside = D.ads.filter((a) => a.opinion?.relevant && a.opinion.dna), comps = [...new Set(inside.map((a) => a.comp || a.advertiser))];
  if (!inside.length) return "";
  const top = (l, k) => { const m = {}; l.forEach((a) => { m[a.opinion.dna[k]] = (m[a.opinion.dna[k]] || 0) + 1; }); return Object.entries(m).sort((x, y) => y[1] - x[1]); };
  const cell = (l, k) => { const [v, n] = top(l, k)[0]; return `<td><b>${DNA[k][1][v]}</b><meter min="0" max="${l.length}" value="${n}"></meter><span class="soft">${n} من ${l.length}</span></td>`; };
  const used = (k) => new Set(inside.map((a) => a.opinion.dna[k])), skip = ["none", "missing", "neutral", "other"];
  const free = ["hook", "visual", "proof"].map((k) => [DNA[k][0], Object.keys(DNA[k][1]).filter((v) => !used(k).has(v) && !skip.includes(v)).map((v) => DNA[k][1][v])]).filter((x) => x[1].length);
  return `<section class="ins"><h2>DNA الكرييتفز عند كل منافس</h2><p class="soft">أكتر حاجة متكررة في إعلانات كل منافس. التصنيف رأي AI، والعدد محسوب من الإعلانات نفسها.</p>
    <div class="scroll"><table class="dnat"><thead><tr><th>المنافس</th>${Object.values(DNA).map((x) => `<th>${x[0]}</th>`).join("")}</tr></thead><tbody>${comps.map((c) => { const l = inside.filter((a) => (a.comp || a.advertiser) === c); return `<tr><td><b>${esc(c)}</b></td>${Object.keys(DNA).map((k) => cell(l, k)).join("")}</tr>`; }).join("")}</tbody></table></div>
    ${free.length ? `<h3>محدش استخدمها في الإعلانات دي</h3><dl class="facts">${free.map(([n, v]) => `<dt>${n}</dt><dd>${v.join("، ")}</dd>`).join("")}</dl>` : ""}</section>`;
}

const waiting = () => D.ads.filter((a) => !a.opinion?.dna && (a.copy || a.media.length)).length;
const ask = () => D.running ? progressBox() : `<div class="notice"><p>${D.insights.length ? `فيه ${waiting()} إعلان جديد لسه متحللش` : "الإعلانات لسه متحللتش"}.</p><button class="btn sm" id="analyze">حلل الإعلانات</button></div>`;
const bindAsk = () => { if ($("#analyze")) $("#analyze").onclick = auto(D.client.id, { only: "analyze" }); bindProgress(); };

function insights() {
  app.innerHTML = `<div class="head"><div><h1>التحليل</h1><p class="soft">كل كلمة هنا رأي AI، وكل رأي تحته الإعلانات الحقيقية اللي اتبنى عليها. دوس على الصورة تفتح الإعلان.</p></div></div>
    ${D.ads.length ? "" : `<p class="empty">لسه مفيش إعلانات تتحلل.</p>`}${D.failure ? progressBox() : ""}${D.ads.length && waiting() ? ask() : ""}${dnaTable()}${insightList()}${mix()}`;
  wire(app); bindAsk();
}

function changes() {
  const some = D.changes.map((c) => `<section class="ins"><h2>${esc(c.comp)}</h2><p class="soft">من ${day(c.since)} لـ ${day(c.until)}</p>
    ${c.added.length ? `<h3>${c.added.length} إعلان جديد</h3>${thumbs(c.added)}` : ""}${c.gone.length ? `<h3>${c.gone.length} إعلان اختفى من المصدر</h3>${thumbs(c.gone)}` : ""}
    ${c.text.map((t) => `<h3>نص اتغير</h3><p class="copy"><del>${esc(clean(t.old))}</del></p><p class="copy">${esc(clean(t.new))}</p>${thumbs([t.ad])}`).join("")}
    ${c.added.length + c.gone.length + c.text.length ? "" : "<p>مفيش تغيير.</p>"}${c.truncated ? '<p class="soft">وقفنا عند الحد الأقصى للإعلانات، فمش هنقدر نقول إيه اللي اختفى.</p>' : ""}</section>`).join("");
  app.innerHTML = `<div class="head"><div><h1>إيه اللي اتغير</h1><p class="soft">مقارنة بين آخر مرتين جمعنا فيهم إعلانات كل منافس.</p></div></div>${some || `<p class="empty">محتاجين نجمع مرتين على الأقل عشان نقارن. اجمع تاني بعد أسبوع.</p>`}`;
  wire(app);
}

function report() {
  const live = D.competitors.filter((c) => c.status !== "removed"), top = D.ads.filter((a) => a.opinion?.relevant && a.signal).sort((x, y) => y.signal.score - x.signal.score);
  const best = top.filter((a, i) => top.findIndex((b) => b.comp === a.comp && b.opinion.concept === a.opinion.concept) === i).slice(0, 8);
  app.innerHTML = `<div class="report"><div class="head"><div><h1>تقرير إعلانات منافسين ${esc(D.client.name)}</h1><p class="soft">${day(D.today)}. ${D.ads.length} إعلان من ${new Set(D.ads.map((a) => a.comp)).size} منافس، ${COUNTRY[D.client.country]}.</p></div>${Q ? "" : `<button class="btn noprint">احفظه PDF</button>`}</div>
    ${D.insights.length ? "" : ask()}
    <section class="ins"><h2>المنافسين</h2><div class="scroll"><table><thead><tr><th>المنافس</th><th>النوع</th><th>الدرجة (تقدير)</th><th>الإعلانات</th><th>السبب</th></tr></thead><tbody>${live.map((c) => `<tr><td><b>${esc(c.name)}</b><br><span class="ltr soft">${esc(c.domain)}</span></td><td>${TYPE[c.type] || ""}</td><td>${c.score ?? "مش محسوبة"}</td><td>${c.ads}</td><td class="reason">${esc(c.reason)}</td></tr>`).join("")}</tbody></table></div></section>
    ${dnaTable()}${insightList()}${mix()}
    ${best.length ? `<section class="ins"><h2>أقوى الإشارات</h2><p class="soft">واحد من كل فكرة. الإشارة = أيام الظهور + عدد النسخ + تكرار الفكرة. مش دليل على مبيعات.</p><div class="ads"></div></section>` : ""}
    <p class="soft">المصادر: ${[...new Set(D.ads.map((a) => a.added_by === "person" ? `${PLATFORM[a.platform]} (إضافة يدوية)` : "Google Ads Transparency Center"))].join("، ")}. الأرقام غير المنشورة مش موجودة في التقرير، ومفيش أرقام مبيعات أو أرباح.</p></div>`;
  if (best.length) cards($(".ads"), best);
  $$("img", app).forEach((i) => { i.loading = "eager"; });
  if ($(".noprint")) $(".noprint").onclick = () => print();
  bindAsk();
  wire(app);
}

/* ---------- routing ---------- */
const VIEWS = { competitors, ads: gallery, insights, changes, report, add: addAd };
async function route() {
  clearInterval(poll);
  if (box.open) box.close();
  const [, id, view] = location.hash.split("/");
  try {
    if (!id) return await home();
    if (D?.client.id !== +id) { F = {}; picked.clear(); }
    await load(+id);
    tabs(+id, view === "add" ? "ads" : view);
    (VIEWS[view] || gallery)();
    scrollTo(0, 0);
    if (["competitors", "insights"].includes(view)) poll = setInterval(async () => {
      if (!D.running) return;
      const typing = $(".addform input")?.value;
      try { await load(+id); VIEWS[view](); if (typing && view === "competitors") $(".addform input").value = typing; } catch { /* the next tick tries again */ }
    }, 4000);
  } catch (e) { app.innerHTML = `<p class="empty error">${esc(e.message)}</p>`; }
}
addEventListener("hashchange", route);
if (Q) B.onchange(() => { if (!location.hash.split("/")[1]) { if ($("#queue") && !$("#url").value && document.activeElement !== $("#url")) home(); else queue(); } });
route();
