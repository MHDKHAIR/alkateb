const $ = (id) => document.getElementById(id);
let ar = localStorage.getItem("katebLanguage") !== "en";
const t = (a, b) => (ar ? a : b);
const esc = (value) =>
  String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
const url = "/api/meetings";
let info,
  generation = 0,
  timer;
const sample = {
  id: "sample",
  title: "مراجعة إطلاق تطبيق «مسار»",
  language: "ar",
  state: "ready",
  date: 1768212000,
  lines: [
    [
      "سارة",
      0,
      "صباح الخير. خلّونا نراجع جاهزية تطبيق مسار، خصوصًا الـ API والدفع.",
    ],
    ["عمر", 19, "الـ API جاهز، بس لسه عندنا مشكلة في الدفع على iOS."],
    [
      "سارة",
      37,
      "اتفقنا نبدأ النسخة التجريبية يوم ١٨ يناير على Android بس. ما اعتمدنا إطلاق iOS.",
    ],
    ["عمر", 52, "أنا هراجع مشكلة الدفع وأرسل تقرير الاختبار يوم الخميس."],
    ["ليان", 67, "طيب مين راح يوافق على إطلاق iOS بعد الاختبار؟"],
    ["سارة", 82, "لسه ما حددنا. ليان، جهزي دعوات التجربة لو سمحتي."],
    ["ليان", 91, "تمام، عليّ تجهيز الدعوات."],
  ].map(([speaker, time, text]) => ({ speaker, time, text })),
  report: {
    summary:
      "الفريق جاهز لتجربة تطبيق «مسار» على Android. ما زالت مشكلة الدفع على iOS قيد المراجعة ولم يُعتمد إطلاقه.",
    decisions: [
      { text: "بدء التجربة على Android فقط يوم ١٨ يناير.", source: 3 },
    ],
    actions: [
      {
        text: "مراجعة مشكلة الدفع وإرسال تقرير الاختبار.",
        owner: "عمر",
        due: "يوم الخميس",
        source: 4,
      },
      { text: "تجهيز دعوات التجربة.", owner: "ليان", due: null, source: 7 },
    ],
    questions: [{ text: "من سيوافق على إطلاق iOS بعد الاختبار؟", source: 5 }],
  },
};
function message(code) {
  return (
    {
      invalid: t("تحقق من الحقول والموافقة.", "Check the fields and consent."),
      keys: t("أكمل إعداد مفاتيح الخدمة أولاً.", "Complete API setup first."),
      link: t(
        "أدخل رابط انضمام Microsoft Teams صالحًا.",
        "Enter a valid Microsoft Teams join URL.",
      ),
      past: t("اختر وقتًا في المستقبل.", "Choose a time in the future."),
      duplicate: t(
        "تمت إضافة هذا الاجتماع بالفعل.",
        "This meeting was already added.",
      ),
      uncertain: t(
        "تعذر تأكيد الانضمام. راجع لوحة Recall قبل إعادة المحاولة لتجنب التكرار.",
        "Could not confirm creation. Check Recall before retrying to avoid a duplicate bot.",
      ),
      rejected: t(
        "رفضت Recall الطلب. تحقق من الرابط والمفاتيح والمنطقة وإعدادات Soniox.",
        "Recall rejected the request. Check the link, keys, region and Soniox setup.",
      ),
      poll: t(
        "تعذّر تحديث الحالة. سنحاول تلقائيًا.",
        "Status unavailable. Retrying automatically.",
      ),
      bot: t(
        "تعذر حضور الاجتماع. راجع سجل البوت في Recall.",
        "Attendance failed. Check the bot log in Recall.",
      ),
      empty: t(
        "لا يوجد نص قابل للمعالجة. تحقق من الملف أو قبول الضيف والصوت.",
        "No speech found. Check the file or guest admission and audio.",
      ),
      expired: t("لم يعد التسجيل متاحًا.", "Recording unavailable."),
      transcription: t(
        "تعذر النسخ. تحقق من إعداد Soniox ورصيده في Recall.",
        "Transcription failed. Check Soniox setup in Recall and available credit.",
      ),
      minutes: t(
        "حُفظ النص وتعذر إعداد المحضر. تحقق من مفتاح OpenAI والرصيد وأعد المحاولة.",
        "Transcript saved. Check OpenAI credentials and credit, then retry minutes.",
      ),
      stop: t(
        "تعذر إيقاف كاتب. تحقق من حالته في Recall.",
        "Could not stop Kateb. Check Recall.",
      ),
      missing: t("الاجتماع غير موجود.", "Meeting not found."),
    }[code] ||
    t("تعذر الاتصال. تحقق من الخادم.", "Connection failed. Check the server.")
  );
}
function status(s) {
  const pair = {
    creating: ["قيد الإرسال", "Submitting"],
    scheduled: ["مجدول", "Scheduled"],
    joining_call: ["جارٍ الانضمام", "Joining"],
    in_waiting_room: ["في الردهة", "In lobby"],
    in_call_recording: ["جارٍ النسخ", "Transcribing"],
    in_call_not_recording: ["بانتظار التسجيل", "Waiting to record"],
    processing: ["جارٍ معالجة النص", "Processing"],
    writing: ["جارٍ إعداد المحضر", "Writing minutes"],
    cancelled: ["ملغى", "Cancelled"],
    ready: ["مكتمل", "Complete"],
    failed: ["تعذر الإكمال", "Failed"],
  }[s];
  return pair ? t(...pair) : s.replaceAll("_", " ");
}
const pill = (s) => `<span class="pill ${esc(s)}">${esc(status(s))}</span>`;
const stamp = (item) =>
  new Date(item.date * 1000).toLocaleString(t("ar-EG", "en-GB"), {
    dateStyle: "medium",
    timeStyle: "short",
  });
const time = (s) =>
  s == null ? "" : new Date(s * 1000).toISOString().slice(11, 19);
async function api(path = "", method = "GET", data) {
  const r = await fetch(url + path, {
    method,
    headers: { "X-Kateb": "1", "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  const result = await r.json();
  if (!r.ok) throw Error(message(result.detail));
  return result;
}
function modal(title, content) {
  $("inside").innerHTML =
    `<div class="bar"><h2>${title}</h2><button id="close" aria-label="${t("إغلاق", "Close")}">✕</button></div>${content}`;
  $("close").onclick = () => $("modal").close();
  $("modal").showModal();
}
$("setup").onclick = () =>
  modal(
    t("إعداد كاتب", "Set up Kateb"),
    `
 <p>${t("ضع المفاتيح في ملف .env على الخادم ثم أعد تشغيله. لا ترفعها إلى GitHub.", "Set keys in the server .env file and restart. Never commit keys to GitHub.")}</p>
 <pre>OPENAI_API_KEY   ${info?.ai ? "✓" : "—"}\nRECALL_API_KEY   ${info?.recall ? "✓" : "—"}</pre>
 <p>${t("أضف مفتاح Soniox في لوحة Recall ضمن Transcription لتفعيل نسخ الكلام. العلامة تعني وجود المفتاح فقط. قد تترتب رسوم.", "Add a Soniox key in the Recall transcription dashboard. Checks indicate key presence only. Provider fees may apply.")}</p>
 <div class="note">${t("جرّب الاجتماع النموذجي بلا مفاتيح. استيراد نص يتطلب مفتاح OpenAI فقط.", "Try the sample without keys. Importing text requires only OpenAI.")}</div>`,
  );
function form(importing) {
  clearTimeout(timer);
  const submit = importing
    ? t("إعداد المحضر", "Create minutes")
    : t("إرسال كاتب", "Send Kateb");
  modal(
    importing
      ? t("استيراد نص", "Import transcript")
      : t("اجتماع Teams جديد", "New Teams meeting"),
    `
 <form id="meeting">
 <label>${t("عنوان الاجتماع", "Meeting title")}<input name="title" required maxlength="150" dir="auto"></label>
 ${
   importing
     ? `
 <label>${t("ملف نصي أو Teams VTT", "Text file or Teams VTT")}<input type="file" id="file" accept=".txt,.vtt"></label>
 <label>${t("نص الاجتماع", "Transcript")}<textarea name="transcript" id="text" required rows="5" dir="auto" maxlength="500000" placeholder="${t("سارة: اتفقنا على…", "Sara: We agreed to…")}"></textarea></label>`
     : `
 <label>${t("رابط الانضمام", "Join link")}<input type="url" required dir="ltr" name="link" maxlength="4096" placeholder="https://teams.microsoft.com/…"></label>
 <label>${t("موعد الانضمام بالتوقيت المحلي (اختياري)", "Local join time (optional)")}<input type="datetime-local" name="when"><small>${t("اتركه فارغًا للانضمام الآن. يُفضّل الحجز قبل ١٠ دقائق.", "Leave blank to join now. Schedule 10+ minutes ahead when possible.")}</small></label>`
 }
 <div class="controls">
 ${importing ? "" : `<label>${t("لغة المتحدثين", "Spoken language")}<select name="speech"><option value="mixed">${t("عربي وإنجليزي", "Arabic + English")}</option><option value="ar">العربية</option><option value="en">English</option></select></label>`}
 <label>${t("لغة المحضر", "Minutes language")}<select name="language"><option value="ar">العربية</option><option value="en">English</option></select></label></div>
 <label>${t("أسماء ومصطلحات خاصة (اختياري)", "Names and terminology (optional)")}<input dir="auto" name="terms" placeholder="مسار، خالد، Power BI"></label>
 <small>${importing ? t("يُرسل النص إلى OpenAI لإعداد المحضر.", "Text goes to OpenAI for minutes.") : t("ينضم Kateb كضيف. تعالج Recall وSoniox الصوت ويتلقى OpenAI النص. قد يتطلب الدخول قبول المضيف.", "Kateb joins as a guest. Recall and Soniox process audio. OpenAI receives text. The host may need to admit Kateb.")}</small>
 <label class="check"><input type="checkbox" name="consent" required>${t("أبلغت المشاركين وحصلت على الموافقات اللازمة للنسخ والمعالجة.", "I notified participants and obtained required consent for transcription and processing.")}</label>
 <div class="error" role="alert" id="error"></div><button class="primary" id="submit">${submit}</button></form>`,
  );
  if (importing)
    $("file").onchange = async (e) => {
      if (e.target.files[0]) $("text").value = await e.target.files[0].text();
    };
  $("meeting").onsubmit = async (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target));
    data.terms = data.terms
      .split(/[,،\n]/)
      .map((s) => s.trim())
      .filter(Boolean);
    data.consent = data.consent === "on";
    data.when = data.when ? new Date(data.when).toISOString() : null;
    $("submit").disabled = true;
    try {
      const created = await api("", "POST", data);
      $("modal").close();
      location.hash = created.id;
    } catch (err) {
      $("error").textContent = err.message;
    } finally {
      if ($("submit")) $("submit").disabled = false;
    }
  };
}
function wave() {
  let bars = "";
  for (let i = 0; i < 82; i++) {
    let h =
      7 +
      Math.pow(Math.sin(i * 0.086), 2) *
        (44 + 155 * Math.sin(i * 0.043) ** 2) *
        (0.53 + 0.47 * Math.sin(i * 7.3) ** 2);
    bars += `<rect x="${i * 6}" y="${150 - h / 2}" width="3" height="${h}" rx="1.5" fill="#99edc3" opacity="${0.28 + 0.65 * Math.sin(i * 0.052) ** 2}"/>`;
  }
  return `<svg class="wave" aria-hidden="true" viewBox="0 0 490 300" preserveAspectRatio="none">${bars}</svg>`;
}
const docIcon =
  '<svg width="25" height="25" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><rect x="5" y="3" width="14" height="18" rx="3"/><path d="M9 8h6M9 12h6M9 16h3"/></svg>';
function normalize(s) {
  return s
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[\u0640\u064B-\u065F]/g, "");
}
function dashboard() {
  const query = $("search")?.value || "";
  $("page").innerHTML = `
 <section class="hero">${wave()}<div><div class="eyebrow"><span aria-hidden="true">◉</span> Microsoft Teams</div>
 <h1>${t("محاضر اجتماعاتك مع كاتب", "Meeting minutes with Kateb")}</h1>
 <p>${t("أرسل رابط الاجتماع لينضم كاتب كضيف ويوثّق النقاش والقرارات والمهام بالعربية أو الإنجليزية.", "Send a Teams link. Kateb joins as a guest and captures discussions, decisions and tasks in Arabic or English.")}</p>
 <div class="buttons"><button id="join" class="primary">＋ ${t("اجتماع جديد", "New meeting")}</button><button class="outline" id="import">↑ ${t("استيراد نص", "Import transcript")}</button></div></div></section>
 <div class="bar"><h2>${t("الاجتماعات", "Meetings")}</h2><input id="search" type="search" aria-label="${t("بحث", "Search")}" placeholder="${t("بحث بالعنوان…", "Search titles…")}"></div><section id="list"></section>`;
  $("join").onclick = () => form(false);
  $("import").onclick = () => form(true);
  $("search").value = query;
  $("search").oninput = renderList;
  renderList();
}
function renderList() {
  const items = [...info.items, sample].filter((m) =>
    normalize(m.title).includes(normalize($("search").value)),
  );
  $("list").innerHTML =
    items
      .map(
        (m) =>
          `<button class="row" data-id="${m.id}"><span class="tile">${docIcon}</span><div><bdi>${esc(m.title)}</bdi>${m === sample ? `<span class="tag">${t("نموذج تجريبي", "Sample")}</span>` : ""}<br><small>${stamp(m)}</small></div>${pill(m.state)}<span class="chevron">${t("‹", "›")}</span></button>`,
      )
      .join("") || t("لا توجد نتائج", "No matches");
  document
    .querySelectorAll("[data-id]")
    .forEach((b) => (b.onclick = () => (location.hash = b.dataset.id)));
}
function report(m) {
  const r = m.report;
  if (!r) return "";
  const l = (a, b) => (m.language === "ar" ? a : b);
  const block = (name, body) =>
    `<section class="card"><h3>${name}</h3>${body}</section>`;
  function group(name, items) {
    return block(
      name,
      items
        .map(
          (i) =>
            `<div class="item"><p>${esc(i.text)}<button class="cite" data-line="${i.source}">${l("المصدر", "Source")} ${i.source}</button></p>${"owner" in i ? `<small>${l("المسؤول", "Owner")} · <bdi>${esc(i.owner || l("غير محدد", "Unassigned"))}</bdi> &nbsp; ${l("الموعد", "Due")} · <bdi>${esc(i.due || l("غير محدد", "Unspecified"))}</bdi></small>` : ""}</div>`,
        )
        .join("") || l("لا يوجد", "None"),
    );
  }
  return `<div lang="${m.language}" dir="${m.language === "ar" ? "rtl" : "ltr"}">${block(l("ملخص الاجتماع", "Summary"), "<p>" + esc(r.summary) + "</p>")}${group(l("القرارات", "Decisions"), r.decisions)}${group(l("المهام", "Actions"), r.actions)}${group(l("الأسئلة المفتوحة", "Open questions"), r.questions)}</div>`;
}
function detail(m) {
  const done = ["ready", "failed", "cancelled"].includes(m.state);
  const sampleMode = m === sample;
  const lines = m.lines
    .map(
      (line, i) =>
        `<div class="turn" id="line${i + 1}"><bdi>${esc(line.speaker || t("متحدث", "Speaker"))}</bdi><time dir="ltr">${time(line.time)}</time><p dir="auto">${esc(line.text)}</p></div>`,
    )
    .join("");
  const button = (id, title, style = "outline") =>
    `<button id="${id}" class="${style}">${title}</button>`;
  $("page").innerHTML = `
 <div class="bar"><button class="back" id="back">${t("→ الاجتماعات", "← Meetings")}</button><div class="buttons">
 ${m.lines.length ? button("print", t("طباعة / حفظ PDF", "Print / Save PDF"), "primary") : ""}
 ${m.error === "minutes" ? button("retry", t("إعادة المحاولة", "Retry")) : ""}
 ${done && !sampleMode ? button("delete", t("حذف محلي", "Delete locally"), "danger") : ""}
 ${!done && !["creating", "processing", "writing"].includes(m.state) ? button("stop", m.state === "scheduled" ? t("إلغاء الموعد", "Cancel meeting bot") : t("إخراج كاتب", "Remove Kateb"), "danger") : ""}
 </div></div><div class="title"><h1 dir="auto">${esc(m.title)}</h1><small>${stamp(m)}</small> &nbsp; ${pill(m.state)}</div>
 ${sampleMode ? `<div class="note">${t("نموذج توضيحي ببيانات خيالية. اختر مصدرًا لعرض النص المرتبط به.", "Fictional sample. Select a source to jump to the corresponding statement.")}</div>` : ""}
 ${m.error ? `<div class="error">${message(m.error)}</div>` : ""}
 ${!done ? `<div class="note">${t("تُحدّث الحالة تلقائيًا. يظهر النص بعد انتهاء الاجتماع.", "Status updates automatically. The transcript appears after the meeting.")}</div>` : ""}
 ${lines ? `<section class="${m.report ? "report" : ""}">${report(m)}<section class="card transcript"><div class="bar"><h3>${t("نص الاجتماع", "Transcript")}</h3>${button("download", t("تنزيل TXT", "Download TXT"))}</div>${lines}</section></section>` : ""}`;
  $("back").onclick = () => (location.hash = "");
  if ($("print")) $("print").onclick = () => window.print();
  document.querySelectorAll("[data-line]").forEach(
    (b) =>
      (b.onclick = () => {
        document
          .querySelectorAll(".flash")
          .forEach((el) => el.classList.remove("flash"));
        const el = $("line" + b.dataset.line);
        el.classList.add("flash");
        el.scrollIntoView({ block: "center", behavior: "smooth" });
      }),
  );
  if ($("download"))
    $("download").onclick = () => {
      const text = m.lines
        .map((l) =>
          [time(l.time), l.speaker, l.text].filter(Boolean).join("  "),
        )
        .join("\n");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(
        new Blob(["\ufeff", text], { type: "text/plain;charset=utf-8" }),
      );
      a.download = "Kateb-" + m.id + ".txt";
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    };
  for (const id of ["stop", "retry", "delete"])
    if ($(id))
      $(id).onclick = async () => {
        if (
          id !== "retry" &&
          !confirm(
            id === "stop"
              ? t("إيقاف حضور كاتب؟", "Stop Kateb attendance?")
              : t(
                  "حذف البيانات المحلية؟ لا يؤثر ذلك على بيانات مزوّدي الخدمة.",
                  "Delete locally? Provider data is unaffected.",
                ),
          )
        )
          return;
        try {
          await api(
            "/" + m.id + (id === "delete" ? "" : "/" + id),
            id === "delete" ? "DELETE" : "POST",
          );
          if (id === "delete") location.hash = "";
          else load();
        } catch (e) {
          alert(e.message);
        }
      };
  return !done;
}
async function load(refresh = false) {
  const n = ++generation;
  clearTimeout(timer);
  document.documentElement.lang = t("ar", "en");
  document.documentElement.dir = t("rtl", "ltr");
  $("switch").textContent = t("English", "العربية");
  const id = location.hash.slice(1);
  try {
    const next = await api();
    const m =
      id === "sample"
        ? sample
        : /^[a-f0-9]{32}$/.test(id)
          ? await api("/" + id)
          : null;
    if (generation !== n) return;
    info = next;
    $("setup").textContent =
      info.ai && info.recall
        ? t("إعدادات الاتصال", "Connections")
        : t("إعداد الخدمة", "Setup");
    $("setup").className = info.ai && info.recall ? "on" : "";
    let active;
    if (m) active = detail(m);
    else {
      if (refresh && $("search")) renderList();
      else dashboard();
      active = info.items.some(
        (x) => !["ready", "failed", "cancelled"].includes(x.state),
      );
    }
    if (active) timer = setTimeout(() => load(true), 6000);
  } catch (e) {
    if (generation === n) {
      $("page").innerHTML = '<p class="error">' + esc(e.message) + "</p>";
      timer = setTimeout(() => load(), 10000);
    }
  }
}
$("home").onclick = () => (location.hash = "");
$("switch").onclick = () => {
  ar = !ar;
  localStorage.setItem("katebLanguage", t("ar", "en"));
  load();
};
$("modal").onclose = () => load(true);
window.onhashchange = () => {
  window.scrollTo(0, 0);
  load();
};
load();
