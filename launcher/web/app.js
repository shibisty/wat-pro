/* WAT Pro launcher UI. Talks to Python through QWebChannel ("backend");
   every backend slot returns a JSON string. window.App is exposed for tests. */
(function () {
  "use strict";
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));
  let B = null;
  const S = { state: null, projects: [], view: "home", draftLaunch: {}, theme: "system", editingSettings: false };

  function call(name, ...args) {
    return new Promise((resolve) => B[name](...args, (raw) => resolve(JSON.parse(raw))));
  }

  // ---------------- i18n ----------------
  function t(key, vars) {
    let s = (S.state && S.state.i18n[key]) || key;
    if (vars) for (const k in vars) s = s.split("{" + k + "}").join(vars[k]);
    return s;
  }
  function applyI18n() {
    $$("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
    $$("[data-i18n-placeholder]").forEach((el) => { el.placeholder = t(el.dataset.i18nPlaceholder); });
    document.documentElement.lang = S.state.language;
    document.documentElement.dir = S.state.rtl ? "rtl" : "ltr";
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function relTime(stamp) {
    if (!stamp) return t("launcher_never_opened");
    const then = Date.parse(stamp.replace(" ", "T") + "Z");
    const sec = Math.round((then - Date.now()) / 1000);
    const units = [["year", 31536000], ["month", 2592000], ["week", 604800], ["day", 86400], ["hour", 3600], ["minute", 60]];
    let rtf;
    try { rtf = new Intl.RelativeTimeFormat(S.state.language, { numeric: "auto" }); } catch (e) { rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" }); }
    for (const [unit, size] of units) if (Math.abs(sec) >= size) return rtf.format(Math.round(sec / size), unit);
    return rtf.format(0, "minute");
  }

  // ---------------- toast / modal / menu ----------------
  let toastTimer = null;
  function toast(text) {
    const el = $("#toast"); el.textContent = text; el.classList.remove("hidden");
    clearTimeout(toastTimer); toastTimer = setTimeout(() => el.classList.add("hidden"), 2600);
  }
  function modal({ title, body, okText, danger, onOk }) {
    $("#modal-title").textContent = title;
    $("#modal-body").innerHTML = body || "";
    $("#modal-error").textContent = "";
    const ok = $("#modal-ok");
    ok.textContent = okText; ok.classList.toggle("danger", !!danger);
    $("#modal").classList.remove("hidden");
    const first = $("#modal-body input"); if (first) { first.focus(); first.select(); }
    return new Promise((resolve) => {
      const close = (v) => { $("#modal").classList.add("hidden"); ok.onclick = null; $("#modal-cancel").onclick = null; resolve(v); };
      ok.onclick = async () => {
        const err = onOk ? await onOk() : null;
        if (err) { $("#modal-error").textContent = err; return; }
        close(true);
      };
      $("#modal-cancel").onclick = () => close(false);
    });
  }
  function projectForm(p) {
    return `<div class="field"><label>${esc(t("launcher_name"))}</label><input id="f-name" value="${esc(p.name || "")}"></div>
            <div class="field"><label>${esc(t("launcher_description"))}</label><textarea id="f-desc">${esc(p.description || "")}</textarea></div>`;
  }
  function hideMenu() { $("#card-menu").classList.add("hidden"); }

  // ---------------- views ----------------
  function show(view) {
    S.view = view; hideMenu();
    $$(".view").forEach((v) => v.classList.toggle("active", v.id === "view-" + view));
    $$(".nav").forEach((n) => n.classList.toggle("active", n.dataset.view === view));
    if (view === "projects") { loadProjects(); setTimeout(() => $("#project-search").focus(), 0); }
    if (view === "settings") renderSettings();
  }
  function applyTheme(theme) { document.body.classList.toggle("dark", theme === "dark"); }

  function renderHome() {
    const v = S.state.versions;
    $("#versions").innerHTML = `${esc(t("launcher_version_program"))}: <b>${esc(v.program)}</b><br>${esc(t("launcher_version_launcher"))}: ${esc(v.launcher)}`;
    const u = S.state.update;
    const statusKey = { store: "launcher_update_store", not_configured: "launcher_update_not_configured", idle: "launcher_update_idle" }[u.state] || "launcher_update_idle";
    $("#update-status").textContent = t(statusKey);
    $("#check-updates-btn").disabled = u.state !== "idle";
    $("#check-updates-btn").classList.toggle("hidden", u.state === "store");
    $("#changelog").textContent = S.state.changelog || "—";
    renderRecent();
  }
  function renderRecent() {
    const recent = S.projects.slice(0, 5);
    $("#recent-projects").innerHTML = recent.length
      ? recent.map((p) => `<button data-open="${esc(p.id)}"><span>${esc(p.name)}</span><span class="muted small">${esc(relTime(p.last_opened_at))}</span></button>`).join("")
      : `<p class="muted">${esc(t("launcher_no_projects"))}</p>`;
  }

  async function loadProjects() {
    const r = await call("listProjects");
    S.projects = r.ok ? r.projects : [];
    renderProjects(); renderRecent();
  }
  function renderProjects() {
    const q = $("#project-search").value.trim().toLowerCase();
    const list = S.projects.filter((p) => !q || p.name.toLowerCase().includes(q) || (p.description || "").toLowerCase().includes(q));
    $("#projects").innerHTML = list.map((p) => `
      <div class="card project" data-open="${esc(p.id)}" tabindex="0">
        <button class="more" data-menu="${esc(p.id)}" title="…">⋯</button>
        <div class="name" title="${esc(p.name)}">${esc(p.name)}</div>
        <div class="desc">${esc(p.description || "")}</div>
        <div class="meta"><span>${esc(t("launcher_scenarios", { count: p.scenario_count }))}</span><span>${esc(relTime(p.last_opened_at))}</span></div>
      </div>`).join("");
    $("#projects-empty").classList.toggle("hidden", S.projects.length > 0);
  }

  async function openProject(id) {
    const p = S.projects.find((x) => x.id === id);
    const r = await call("openProject", id);
    if (r.ok) toast(t("launcher_opening", { name: p ? p.name : "" }));
    else toast(t("launcher_open_failed", { error: r.error }));
    loadProjects();
  }
  async function newProject() {
    let createdId = null;
    const ok = await modal({
      title: t("launcher_btn_new_project"), body: projectForm({}), okText: t("launcher_create"),
      onOk: async () => {
        const name = $("#f-name").value.trim();
        if (!name) return t("error_project_name_empty");
        const r = await call("createProject", name, $("#f-desc").value.trim());
        if (!r.ok) return r.error;
        createdId = r.id; return null;
      },
    });
    if (ok) { await loadProjects(); show("projects"); highlight(createdId); }
  }
  function highlight(id) {
    const el = document.querySelector(`.project[data-open="${CSS.escape(id)}"]`);
    if (el) { el.scrollIntoView({ block: "nearest" }); el.focus(); }
  }
  async function importProject() {
    const r = await call("importProject");
    if (r.ok && r.id) { await loadProjects(); highlight(r.id); toast(t("launcher_imported")); }
    else if (!r.ok) toast(r.error);
  }
  function openMenu(id, anchor) {
    const m = $("#card-menu");
    m.innerHTML = [["open", "launcher_open"], ["edit", "launcher_rename"], ["duplicate", "launcher_duplicate"], ["export", "launcher_export"], ["delete", "launcher_delete"]]
      .map(([a, k]) => `<button data-action="${a}" data-id="${esc(id)}" class="${a === "delete" ? "danger" : ""}">${esc(t(k))}</button>`).join("");
    m.classList.remove("hidden");
    const r = anchor.getBoundingClientRect();
    const left = Math.min(r.right - m.offsetWidth, window.innerWidth - m.offsetWidth - 8);
    m.style.left = Math.max(8, left) + "px";
    m.style.top = Math.min(r.bottom + 4, window.innerHeight - m.offsetHeight - 8) + "px";
  }
  async function menuAction(action, id) {
    hideMenu();
    const p = S.projects.find((x) => x.id === id);
    if (!p) return;
    if (action === "open") return openProject(id);
    if (action === "edit") {
      const ok = await modal({ title: t("launcher_rename"), body: projectForm(p), okText: t("launcher_save"),
        onOk: async () => {
          const name = $("#f-name").value.trim();
          if (!name) return t("error_project_name_empty");
          const r = await call("updateProject", id, name, $("#f-desc").value.trim());
          return r.ok ? null : r.error;
        } });
      if (ok) loadProjects();
    } else if (action === "duplicate") {
      let newId = null;
      const ok = await modal({ title: t("launcher_duplicate"),
        body: `<div class="field"><label>${esc(t("launcher_name"))}</label><input id="f-name" value="${esc(t("project_copy_name", { name: p.name }))}"></div>`,
        okText: t("launcher_duplicate"),
        onOk: async () => {
          const r = await call("duplicateProject", id, $("#f-name").value.trim());
          if (!r.ok) return r.error; newId = r.id; return null;
        } });
      if (ok) { await loadProjects(); highlight(newId); }
    } else if (action === "export") {
      const r = await call("exportProject", id);
      if (r.ok && r.path) toast(t("launcher_exported"));
      else if (!r.ok) toast(r.error);
    } else if (action === "delete") {
      const ok = await modal({ title: t("launcher_delete"), body: `<p>${esc(t("confirm_delete_project", { name: p.name }))}</p>`,
        okText: t("launcher_delete"), danger: true,
        onOk: async () => { const r = await call("deleteProject", id); return r.ok ? null : r.error; } });
      if (ok) loadProjects();
    }
  }

  // ---------------- settings ----------------
  function renderSettings() {
    const st = S.state.settings;
    const sel = $("#set-language");
    sel.innerHTML = `<option value="">${esc(t("launcher_language_auto"))}</option>` +
      S.state.languages.map(([c, n]) => `<option value="${esc(c)}">${esc(n)}</option>`).join("");
    sel.value = st.language || "";
    S.theme = st.theme || "system";
    $$("#set-theme button").forEach((b) => b.classList.toggle("on", b.dataset.value === S.theme));
    $("#set-auto-update").checked = !!st.auto_update;
    $("#set-auto-update").disabled = S.state.store_build;
    $("#set-close-on-start").checked = !!st.close_on_start;
    S.draftLaunch = Object.assign({}, st.launch);
    renderLaunchForm({});
    updatePreview();
  }
  function choiceLabel(spec, value) {
    if (value === "") return t("launcher_default");
    if (spec.key === "lang") { const l = S.state.languages.find((x) => x[0] === value); return l ? l[1] : value; }
    return t(`launch_value_${spec.key}_${value}`) === `launch_value_${spec.key}_${value}` ? value : t(`launch_value_${spec.key}_${value}`);
  }
  function renderLaunchForm(errors) {
    const groups = S.state.launch_groups.map((g) => {
      const fields = S.state.launch_spec.filter((s) => s.group === g).map((s) => {
        const v = S.draftLaunch[s.key];
        let input;
        if (s.kind === "choice") {
          input = `<select data-launch="${s.key}">${s.choices.map((c) => `<option value="${esc(c)}" ${String(v || "") === c ? "selected" : ""}>${esc(choiceLabel(s, c))}</option>`).join("")}</select>`;
        } else if (s.kind === "bool") {
          input = `<label class="check"><input type="checkbox" data-launch="${s.key}" ${v ? "checked" : ""}><span>${esc(s.arg)}</span></label>`;
        } else {
          input = `<input data-launch="${s.key}" ${s.kind === "int" ? 'inputmode="numeric"' : ""} value="${esc(v == null ? "" : v)}" placeholder="${esc(t("launcher_default"))}" class="${errors[s.key] ? "invalid" : ""}">`;
        }
        const hint = t("launch_hint_" + s.key);
        return `<label>${esc(t("launch_param_" + s.key))}</label>${input}` +
          (errors[s.key] ? `<div class="field-error">${esc(t("launcher_error_" + errors[s.key]))}</div>` :
            (hint !== "launch_hint_" + s.key ? `<div class="field-hint">${esc(hint)}</div>` : ""));
      }).join("");
      return `<div class="launch-group"><h3>${esc(t("launch_group_" + g))}</h3><div class="form">${fields}</div></div>`;
    });
    $("#launch-form").innerHTML = groups.join("");
  }
  function readLaunchForm() {
    const out = {};
    $$("[data-launch]").forEach((el) => { out[el.dataset.launch] = el.type === "checkbox" ? el.checked : el.value; });
    return out;
  }
  async function updatePreview() {
    S.draftLaunch = readLaunchForm();
    const r = await call("previewCommand", JSON.stringify(S.draftLaunch));
    $("#command-preview").textContent = r.ok ? r.command : "";
    $$("[data-launch]").forEach((el) => el.classList.toggle("invalid", !!(r.errors || {})[el.dataset.launch]));
  }
  async function saveSettings() {
    const payload = {
      language: $("#set-language").value, theme: S.theme,
      auto_update: $("#set-auto-update").checked, close_on_start: $("#set-close-on-start").checked,
      launch: readLaunchForm(),
    };
    const r = await call("saveSettings", JSON.stringify(payload));
    if (!r.ok) { renderLaunchForm(r.errors || {}); toast(t("launcher_fix_errors")); return false; }
    await refreshState();
    renderSettings();
    $("#saved-note").classList.remove("hidden");
    setTimeout(() => $("#saved-note").classList.add("hidden"), 2000);
    return true;
  }

  // ---------------- wiring ----------------
  async function refreshState() {
    const r = await call("state");
    S.state = r;
    applyTheme(r.theme); applyI18n(); renderHome();
  }
  function wire() {
    $$(".nav").forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));
    $("#start-btn").addEventListener("click", () => show("projects"));
    $("#new-project-btn").addEventListener("click", newProject);
    $("#empty-new-btn").addEventListener("click", newProject);
    $("#import-btn").addEventListener("click", importProject);
    $("#project-search").addEventListener("input", renderProjects);
    $("#project-search").addEventListener("keydown", (e) => {
      if (e.key === "Enter") { const first = $(".project"); if (first) openProject(first.dataset.open); }
    });
    document.addEventListener("click", (e) => {
      const more = e.target.closest("[data-menu]");
      if (more) { e.stopPropagation(); openMenu(more.dataset.menu, more); return; }
      const act = e.target.closest("#card-menu [data-action]");
      if (act) { menuAction(act.dataset.action, act.dataset.id); return; }
      hideMenu();
      const open = e.target.closest("[data-open]");
      if (open) openProject(open.dataset.open);
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { hideMenu(); if (!$("#modal").classList.contains("hidden")) $("#modal-cancel").click(); }
      if (e.key === "Enter" && !$("#modal").classList.contains("hidden") && e.target.tagName !== "TEXTAREA") $("#modal-ok").click();
      if (e.key === "Enter" && e.target.classList && e.target.classList.contains("project")) openProject(e.target.dataset.open);
    });
    $$("#set-theme button").forEach((b) => b.addEventListener("click", () => {
      S.theme = b.dataset.value;
      $$("#set-theme button").forEach((x) => x.classList.toggle("on", x === b));
    }));
    $("#launch-form").addEventListener("input", updatePreview);
    $("#launch-form").addEventListener("change", updatePreview);
    $("#reset-launch-btn").addEventListener("click", () => { S.draftLaunch = {}; renderLaunchForm({}); updatePreview(); });
    $("#save-settings-btn").addEventListener("click", saveSettings);
    $("#check-updates-btn").addEventListener("click", () => toast(t("launcher_update_not_configured")));
  }

  async function init() {
    wire();
    await refreshState();
    await loadProjects();
    show("home");
    document.body.classList.remove("loading");
    window.App.ready = true;
  }

  window.App = { ready: false, S, show, call, loadProjects, saveSettings, openProject, menuAction, newProject, t,
                 setLaunch: (values) => { S.draftLaunch = values; renderLaunchForm({}); return updatePreview(); } };
  new QWebChannel(qt.webChannelTransport, (channel) => { B = channel.objects.backend; init(); });
})();
