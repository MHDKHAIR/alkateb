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
      models: t(
        "ملفات النماذج غير مكتملة. افتح إعداد النماذج.",
        "Model files missing. Check model setup.",
      ),
      terms: t(
        "أدخل حتى ٤٠ مصطلحًا بإجمالي ٤٠٠ حرف.",
        "Use up to 40 terms and 400 characters in total.",
      ),
      size: t(
        "اختر ملفًا غير فارغ لا يتجاوز ١ غيغابايت.",
        "Select a nonempty file up to 1 GiB.",
      ),
      storage: t("تحقق من مساحة التخزين المحلية.", "Check local disk space."),
      duration: t(
        "قسّم التسجيل إلى مقاطع لا تتجاوز ٣ ساعات.",
        "Split recordings longer than three hours.",
      ),
      audio: t(
        "تعذرت قراءة الصوت. جرّب ملف WAV أو MP3.",
        "Cannot decode audio. Try a WAV or MP3 file.",
      ),
      empty: t("لم يُكتشف كلام واضح.", "No speech detected."),
      transcription: t(
        "تعذّر النسخ. تحقق من ملفات النماذج وذاكرة البطاقة و CUDA، ثم أعد رفع الملف.",
        "Transcription failed. Check model files, GPU memory and CUDA, then upload again.",
      ),
      minutes: t(
        "حُفظ النص. تحقق من نموذج المحضر وذاكرة البطاقة ثم أعد المحاولة.",
        "Transcript saved. Check the minutes model and GPU memory, then retry.",
      ),
      legacy: t(
        "اجتماع من الإصدار السابق. تحقق من أي حجوزات في الخدمة السابقة.",
        "Legacy meeting. Check previous bookings with the original service.",
      ),
      missing: t("الاجتماع غير موجود.", "Meeting not found."),
    }[code] ||
    t("تعذر الاتصال. تحقق من الخادم.", "Connection failed. Check the server.")
  );
}
function status(s) {
  const pair = {
    queued: ["في الانتظار", "Queued"],
    transcribing: ["جارٍ نسخ الصوت", "Transcribing"],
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
    headers:
      data instanceof FormData
        ? { "X-Kateb": "1" }
        : { "X-Kateb": "1", "Content-Type": "application/json" },
    body: data instanceof FormData ? data : JSON.stringify(data),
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
    t("النماذج المحلية", "Local models"),
    `<p>${t("تعمل المعالجة على جهازك. تُظهر العلامات وجود الملفات فقط.", "Processing stays on your computer. Checks indicate file presence only.")}</p>
    <pre>Whisper     ${info.models.whisper ? "✓" : "—"}
Qwen        ${info.models.minutes ? "✓" : "—"}
${t("المتحدثون", "Speakers")}    ${info.models.speakers ? "✓" : "—"}
${info.models.device}</pre>
    <div class="note">${t("نزّل النماذج مرة واحدة بعد تثبيت المتطلبات. يمكنك بعدها قطع الإنترنت.", "After installing dependencies, download the models once. You can then disconnect.")}<pre>python prepare_models.py</pre></div>`,
  );
function form(importing) {
  clearTimeout(timer);
  const submit = importing
    ? t("إعداد المحضر", "Create minutes")
    : t("نسخ وإعداد المحضر", "Transcribe and create minutes");
  modal(
    importing
      ? t("استيراد نص", "Import transcript")
      : t("رفع تسجيل", "Upload recording"),
    `
 <form id="meeting">
 <label>${t("عنوان الاجتماع", "Meeting title")}<input name="title" required maxlength="150" dir="auto"></label>
 ${
   importing
     ? `
 <label>${t("ملف نصي أو Teams VTT", "Text file or Teams VTT")}<input type="file" id="file" accept=".txt,.vtt"></label>
 <label>${t("نص الاجتماع", "Transcript")}<textarea name="transcript" id="text" required rows="5" dir="auto" maxlength="500000" placeholder="${t("سارة: اتفقنا على…", "Sara: We agreed to…")}"></textarea></label>`
     : `
 <label class="picker">${t("ملف الصوت أو تسجيل الاجتماع", "Audio or meeting recording")}<input id="audio" type="file" required accept=".wav,.mp3,.m4a,.mp4,.flac,.aac,.ogg,.opus,.webm,.mkv"><small dir="ltr">WAV · MP3 · M4A · MP4 · FLAC · AAC · OGG · Opus · WebM · MKV</small><br><small>${t("حتى ٣ ساعات و١ غيغابايت", "Up to 3 hours and 1 GiB")}</small></label>
 <label class="check"><input name="speakers" type="checkbox" ${info.models.speakers ? "checked" : "disabled"}>${t("تمييز المتحدثين بالأرقام (تقديري)", "Estimate numbered speaker labels")}</label>`
 }
 <div class="controls">
 ${importing ? "" : `<label>${t("لغة المتحدثين", "Spoken language")}<select name="speech"><option value="ar">العربية</option><option value="mixed">${t("عربي وإنجليزي", "Arabic + English")}</option><option value="en">English</option></select></label>`}
 <label>${t("لغة المحضر", "Minutes language")}<select name="language"><option value="ar">العربية</option><option value="en">English</option></select></label></div>
 <label>${t("أسماء ومصطلحات خاصة (اختياري)", "Names and terminology (optional)")}<input dir="auto" name="terms" placeholder="مسار، خالد، Power BI"></label>
 <small>${t("تتم المعالجة محليًا. تُحذف نسخة الصوت بعد النسخ.", "Processed locally. The temporary audio copy is deleted after transcription.")}</small>
 <label class="check"><input type="checkbox" name="consent" required>${t("أبلغت المشاركين وحصلت على الموافقات اللازمة للنسخ والمعالجة.", "I notified participants and obtained required consent for transcription and processing.")}</label>
 <div class="error" role="alert" id="error"></div><button class="primary" id="submit">${submit}</button></form>`,
  );
  if (importing)
    $("file").onchange = async (e) => {
      if (e.target.files[0]) $("text").value = await e.target.files[0].text();
    };
  if (!importing)
    $("audio").onchange = () => {
      const file = $("audio").files[0];
      const title = $("meeting").elements.title;
      if (file && !title.value)
        title.value = file.name.replace(/\.[^.]+$/, "").slice(0, 150);
    };
  $("meeting").onsubmit = async (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target));
    data.terms = data.terms
      .split(/[,،\n]/)
      .map((s) => s.trim())
      .filter(Boolean);
    data.consent = data.consent === "on";
    $("submit").disabled = true;
    $("submit").textContent = t("جارٍ الحفظ محليًا…", "Saving locally…");
    try {
      let body = data;
      if (!importing) {
        const file = $("audio").files[0];
        if (!file.size || file.size > 1024 ** 3) throw Error(message("size"));
        data.speakers = data.speakers === "on";
        body = new FormData();
        body.append("metadata", JSON.stringify(data));
        body.append("audio", file);
      }
      const created = await api(importing ? "" : "/audio", "POST", body);
      $("modal").close();
      location.hash = created.id;
    } catch (err) {
      $("error").textContent = err.message;
    } finally {
      if ($("submit")) {
        $("submit").disabled = false;
        $("submit").textContent = submit;
      }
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
 <section class="hero">${wave()}<div><div class="eyebrow"><span aria-hidden="true">◉</span> ${t("معالجة محلية دون إنترنت", "Offline processing")}</div>
 <h1>${t("محاضر اجتماعاتك مع كاتب", "Meeting minutes with Kateb")}</h1>
 <p>${t("ارفع تسجيلًا لتحصل على نص مع توقيت الكلام وملخص وقرارات ومهام بالعربية أو الإنجليزية. تبقى ملفاتك على جهازك.", "Turn a recording into a timestamped transcript, decisions and tasks in Arabic or English. Your files stay on this computer.")}</p>
 <div class="buttons"><button id="upload" class="primary">↑ ${t("رفع تسجيل", "Upload recording")}</button><button class="outline" id="import">＋ ${t("استيراد نص", "Import transcript")}</button></div></div></section>
 <div class="bar"><h2>${t("الاجتماعات", "Meetings")}</h2><input id="search" type="search" aria-label="${t("بحث", "Search")}" placeholder="${t("بحث بالعنوان…", "Search titles…")}"></div><section id="list"></section>`;
  $("upload").onclick = () => form(false);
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
  </div></div><div class="title"><h1 dir="auto">${esc(m.title)}</h1><small>${stamp(m)}</small> &nbsp; ${pill(m.state)}</div>
 ${sampleMode ? `<div class="note">${t("نموذج توضيحي ببيانات خيالية. اختر مصدرًا لعرض النص المرتبط به.", "Fictional sample. Select a source to jump to the corresponding statement.")}</div>` : ""}
 ${m.error ? `<div class="error">${message(m.error)}</div>` : ""}
 ${!done ? `<div class="note">${t("اترك التطبيق قيد التشغيل. تُعالج الاجتماعات بالتتابع وتُحدّث الحالة تلقائيًا.", "Keep Kateb running. Recordings are processed one at a time. Status updates automatically.")}</div>` : ""}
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
  for (const id of ["retry", "delete"])
    if ($(id))
      $(id).onclick = async () => {
        if (
          id !== "retry" &&
          !confirm(
            t(
              "حذف النص والمحضر من هذا الجهاز؟",
              "Delete the transcript and minutes from this computer?",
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
      info.models.minutes && info.models.whisper
        ? t("النماذج المحلية", "Local models")
        : t("إعداد النماذج", "Model setup");
    $("setup").className =
      info.models.minutes && info.models.whisper ? "on" : "";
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
