// Builds the pages and runs the tools.
import { FileList } from "./filelist.js";
import { Preview } from "./preview.js";
import { installReporting, showReport } from "./report.js";
import { askSignature } from "./signature.js";
import { GROUPS, TOOLS, toolById } from "./tools.js";
import { AppError, baseName, download, el, icon, makeZip, releasesUrl, sizeText, uniquePaths } from "./util.js";
import { APP_NAME, CHANGELOG, DEVELOPER, RELEASE_DATE, VERSION } from "./version.js";

const $ = (id) => document.getElementById(id);
const statusText = $("status"), progress = $("progress"), cancelButton = $("cancel"), resultsBox = $("results");
const statusBar = $("status-bar"), closeButton = $("status-close"), nextBox = $("next");

const pages = new Map();        // id -> {root, list?}
let activeId = null;
let running = null;             // the context of the job in progress

const preview = new Preview({ onAdjusted: () => pages.get(activeId)?.list?.refresh() });

// ---------- tool pages ----------
function field(option, onChange) {
  const id = `opt-${option.id}-${Math.random().toString(36).slice(2, 7)}`;
  const hint = option.hint ? el("small", { class: "hint muted" }, option.hint) : null;
  if (option.type === "signature") {
    let value = null;
    const picture = el("img", { class: "sig-preview", alt: "Your signature", hidden: true });
    const choose = async () => {
      const drawn = await askSignature();
      if (!drawn) return;
      value = drawn;
      picture.src = drawn;
      picture.hidden = false;
      button.replaceChildren(icon("pen"), "Change signature");
      onChange();
    };
    const button = el("button", { type: "button", id, onclick: choose }, icon("pen"), "Add signature");
    const row = el("div", { class: "option" }, el("label", { for: id }, option.label), button, picture);
    return { row, read: () => value, option: { ...option, required: true }, choose };
  }
  let input;
  if (option.type === "select") {
    input = el("select", { id }, option.choices.map(([value, label]) => el("option", { value }, label)));
    if (option.value) input.value = option.value;
  } else if (option.type === "checkbox") {
    input = el("input", { id, type: "checkbox" });
  } else {
    input = el("input", { id, type: option.type, value: option.value ?? "", placeholder: option.placeholder, min: option.min });
  }
  input.addEventListener("input", onChange);
  const row = option.type === "checkbox"
    ? el("div", { class: "option check" }, input, el("label", { for: id }, option.label), hint)
    : el("div", { class: "option" }, el("label", { for: id }, option.label), input, hint);
  const read = () => (option.type === "checkbox" ? input.checked : option.type === "number" ? Number(input.value) : input.value);
  return { row, read, option };
}

function buildToolPage(tool) {
  const fields = [];
  const values = () => Object.fromEntries(fields.map((f) => [f.option.id, f.read()]));
  const refresh = () => {
    const now = values();
    for (const f of fields) f.row.hidden = f.option.showIf ? !f.option.showIf(now) : false;
    const count = list.checked.length;
    const missing = fields.find((f) => f.option.required && !f.read());
    const need = missing || !count ? "" : tool.needs?.(list.checked) ?? "";
    hint.textContent = missing ? `${missing.option.label} needed: use the button above` : need || `${count} of ${list.entries.length} files selected`;
    run.disabled = count === 0 || !!running || !!missing || !!need;
  };
  const list = new FileList({
    accept: tool.accept,
    onSelect: (entry) => activeId === tool.id && preview.show(entry),
    onChange: refresh,
  });
  for (const option of tool.options) {
    fields.push(field(option, () => { refresh(); if (option.type === "signature" && activeId === tool.id) preview.updateStamps(); }));
  }
  // Tools that put a picture on the page (Sign PDF) let the user click the preview to choose the place.
  const stamper = tool.place ? { signature: () => values().signature, changed: refresh, add: () => fields.find((f) => f.choose)?.choose() } : null;
  const hint = el("span", { class: "muted" });
  const run = el("button", { type: "button", class: "primary big", onclick: () => start(tool, list, values()) }, tool.action);
  const slot = el("div", { class: "preview-slot" });
  const statusSlot = el("div", { class: "status-slot" });
  const root = el("section", { class: "panel tool-body", hidden: true },
    el("div", { class: "tool-head" },
      el("a", { class: "back", href: "#home" }, icon("back"), "All tools"),
      el("div", { class: "title-row" },
        el("span", { class: `tile ${tool.group}` }, icon(tool.icon)),
        el("h1", {}, tool.title)),
      el("p", { class: "muted" }, tool.subtitle)),
    el("div", { class: "card files-card" }, list.root),
    slot,
    el("div", { class: "side" },
      el("div", { class: "card options-card" },
        el("h2", {}, "Options"),
        el("div", { class: "options" }, fields.map((f) => f.row)),
        el("div", { class: "actions" }, hint, run)),
      statusSlot));
  refresh();
  return { root, list, refresh, tool, slot, statusSlot, stamper };
}

// ---------- running a tool ----------
function setBusy(busy) {
  statusBar.hidden = false;
  cancelButton.hidden = progress.hidden = !busy;
  closeButton.hidden = busy;
  cancelButton.disabled = false;
  statusText.className = "";
  for (const page of pages.values()) page.refresh?.();
}

function newContext() {
  const ctx = {
    cancelled: false,
    errors: [],
    progress(done, total, message) {
      if (total) { progress.max = total; progress.value = done; } else progress.removeAttribute("value");
      statusText.textContent = message;
    },
    /** Run fn for each item; one failure does not stop the others. */
    async each(items, fn) {
      const found = [];
      for (const [number, item] of items.entries()) {
        if (ctx.cancelled) break;
        ctx.progress(number, items.length, `Working on ${item.file.name}…`);
        try {
          const result = await fn(item);
          found.push(...[result].flat().filter(Boolean));
        } catch (error) {
          ctx.errors.push(error instanceof AppError ? error.message : `${item.file.name}: ${error.message}`);
          if (!(error instanceof AppError)) console.error(error);
        }
        // Let the page redraw between files.
        await new Promise((resolve) => setTimeout(resolve));
      }
      return found;
    },
  };
  return ctx;
}

async function start(tool, list, options) {
  const entries = list.checked;
  if (running || !entries.length) return;
  const ctx = running = newContext();
  resultsBox.replaceChildren();
  resultsBox.hidden = nextBox.hidden = true;
  setBusy(true);
  ctx.progress(0, 0, "Starting…");
  let outcome = { results: [] };
  try {
    outcome = await tool.run(entries, options, ctx);
  } catch (error) {
    ctx.errors.push(error instanceof AppError ? error.message : `Unexpected error: ${error.message}`);
    if (!(error instanceof AppError)) console.error(error);
  }
  running = null;
  setBusy(false);
  await finish(tool, list, outcome, ctx);
}

/** After a PDF tool: offer to carry on with the new PDFs in another tool, with no download in between. */
const FOLLOW_UP = ["compress", "numbers", "watermark", "sign", "split", "merge", "remove", "rotate"];
function showNext(tool, results) {
  nextBox.replaceChildren();
  const pdfs = results.filter((item) => /\.pdf$/i.test(item.path));
  if (!pdfs.length || pdfs.length !== results.length || pdfs.length > 20) return;
  const chips = FOLLOW_UP.filter((id) => id !== tool.id).map((id) => toolById(id)).map((other) =>
    el("button", { type: "button", class: "chip", onclick: () => {
      pages.get(other.id).list.add(pdfs.map((item) => new File([item.blob], baseName(item.path), { type: "application/pdf" })));
      location.hash = other.id;
    } }, icon(other.icon), other.nav));
  nextBox.append(el("span", { class: "muted" }, "Keep working with the result:"), ...chips);
  nextBox.hidden = false;
}

async function finish(tool, list, outcome, ctx) {
  const results = uniquePaths(outcome.results ?? []);
  const parts = [ctx.cancelled ? "Cancelled" : "Done"];
  resultsBox.replaceChildren();
  resultsBox.hidden = nextBox.hidden = true;

  if (results.length) {
    parts.push(`${results.length} file(s) created`);
    if (outcome.note) parts.push(outcome.note);
    let zip = null;
    const getZip = async () => (zip ??= await makeZip(results));
    const zipName = outcome.zipName ?? "files.zip";
    const rows = results.slice(0, 8).map((item) =>
      el("div", { class: "result" },
        el("span", { class: "name", title: item.path }, baseName(item.path)),
        el("span", { class: "muted" }, sizeText(item.blob.size)),
        el("button", { type: "button", class: results.length === 1 ? "primary" : "", onclick: () => download(item.blob, baseName(item.path)) },
          icon("download"), "Download")));
    if (results.length > 8) rows.push(el("p", { class: "muted" }, `…and ${results.length - 8} more in the zip`));
    if (results.length > 1) {
      rows.unshift(el("div", { class: "result" },
        el("strong", { class: "name" }, `All ${results.length} files`),
        el("button", { type: "button", class: "primary", onclick: async () => download(await getZip(), zipName) },
          icon("download"), "Download zip")));
    }
    resultsBox.append(...rows, el("div", { class: "result-actions" },
      el("button", { type: "button", class: "quiet", onclick: () => { list.clear(); hideStatus(); } }, "Start over with new files")));
    resultsBox.hidden = false;
    showNext(tool, results);
  }

  if (ctx.errors.length) {
    parts.push(`${ctx.errors.length} failed`);
    resultsBox.hidden = false;
    resultsBox.append(el("div", { class: "errors" },
      el("strong", {}, "Some files could not be converted"),
      el("ul", {}, ctx.errors.slice(0, 8).map((message) => el("li", {}, message))),
      el("button", { type: "button", onclick: () => showReport("Some files could not be converted.", ctx.errors.join("\n")) },
        "Report problem…")));
  }
  statusText.textContent = parts.join("  ·  ");
  statusText.className = ctx.errors.length && !results.length ? "bad" : "good";
  statusBar.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

cancelButton.addEventListener("click", () => {
  if (!running) return;
  running.cancelled = true;
  cancelButton.disabled = true;
  statusText.textContent = "Cancelling after the current step…";
});

function hideStatus() {
  if (running) return;
  statusBar.hidden = true;
  resultsBox.replaceChildren();
  nextBox.replaceChildren();
}
closeButton.addEventListener("click", hideStatus);

// ---------- other pages ----------
function aboutPage() {
  return el("section", { class: "panel about card", hidden: true },
    el("img", { class: "logo big", src: "logo.svg", alt: "", width: 88, height: 88 }),
    el("h1", {}, APP_NAME),
    el("p", { class: "muted" }, `Web version ${VERSION}  ·  ${RELEASE_DATE}`),
    el("p", { class: "strong" }, `Developed by ${DEVELOPER}`),
    el("p", { class: "muted" }, "Works in your browser. Your files never leave your device."),
    el("button", { type: "button", onclick: () => showReport("Report a problem", "(no error message)") }, "Report a problem"),
    CHANGELOG.map(([version, changes]) => el("div", { class: "changes" },
      el("h3", {}, `What's in version ${version}`),
      el("ul", {}, changes.map((change) => el("li", {}, change))))));
}

function desktopPage() {
  const url = releasesUrl();
  return el("section", { class: "panel about card", hidden: true },
    el("h1", {}, "Windows app"),
    el("p", { class: "muted" }, "Some things a website cannot do. The free Windows app adds:"),
    el("ul", { class: "plain" },
      el("li", {}, "Word, PowerPoint and Excel to PDF, with the layout of your installed Microsoft Office"),
      el("li", {}, "PDF to Word (editable text)"),
      el("li", {}, "Working offline, with no browser needed"),
      el("li", {}, "Preview of Office files")),
    url
      ? el("div", { class: "actions" },
          el("a", { class: "button primary big", href: `${url}/download/iSayangPDF.exe`, rel: "noopener" }, icon("download"), "Download for Windows"),
          el("a", { href: url, target: "_blank", rel: "noopener" }, "All downloads and release notes"))
      : el("p", { class: "muted" }, "The download link appears here once the site is published on GitHub."),
    el("p", { class: "muted" }, "Windows 10 (version 1809 or later) or Windows 11, 64-bit. Microsoft Office is needed for the Office features. No installation: download and double-click."));
}

// ---------- page frame ----------
const pagesBox = $("pages");
const home = $("home");
for (const tool of TOOLS) {
  const page = buildToolPage(tool);
  pages.set(tool.id, page);
  pagesBox.append(page.root);
}
for (const [id, root] of [["desktop", desktopPage()], ["about", aboutPage()]]) {
  pages.set(id, { root });
  pagesBox.append(root);
}

// ---------- home page ----------
function homePage() {
  const search = el("input", { type: "search", id: "search", placeholder: "Search tools, for example merge or compress", "aria-label": "Search tools" });
  let group = "all";
  const grid = el("div", { class: "tool-grid" });
  const tabs = el("div", { class: "tabs", role: "tablist" });
  const empty = el("p", { class: "muted empty", hidden: true }, "No tool matches your search.");

  const cards = TOOLS.map((tool) => ({
    tool,
    node: el("a", { class: "tool-card", href: `#${tool.id}`, "data-tool": tool.id },
      el("span", { class: `tile ${tool.group}` }, icon(tool.icon)),
      el("h3", {}, tool.nav),
      el("p", {}, tool.desc)),
  }));
  const windowsCard = el("a", { class: "tool-card promo", href: "#desktop" },
    el("span", { class: "tile promo" }, icon("desktop")),
    el("h3", {}, "Word, Excel, PowerPoint to PDF"),
    el("p", {}, "These need Microsoft Office on your PC. Get the free Windows app."));
  grid.append(...cards.map((card) => card.node), windowsCard);

  const apply = () => {
    const query = search.value.trim().toLowerCase();
    let shown = 0;
    for (const { tool, node } of cards) {
      const match = (group === "all" || tool.group === group) && (!query || `${tool.nav} ${tool.desc}`.toLowerCase().includes(query));
      node.hidden = !match;
      shown += match;
    }
    windowsCard.hidden = group !== "all" && group !== "convert" || (!!query && !/word|excel|powerpoint|office|windows/.test(query));
    empty.hidden = shown > 0 || !windowsCard.hidden;
    for (const tab of tabs.children) tab.setAttribute("aria-selected", String(tab.dataset.group === group));
  };
  for (const [id, label] of [["all", "All"], ...GROUPS]) {
    tabs.append(el("button", { type: "button", role: "tab", "data-group": id, onclick: () => { group = id; apply(); } }, label));
  }
  search.addEventListener("input", apply);
  apply();

  const feature = (name, title, text) => el("div", { class: "feature" }, el("span", { class: "tile soft" }, icon(name)), el("h3", {}, title), el("p", { class: "muted" }, text));
  home.append(
    el("div", { class: "hero" },
      el("h1", {}, "Every PDF and picture tool, in one place"),
      el("p", { class: "lead" }, "Merge, split, compress, convert, sign and more. Free, with no sign-up, and your files never leave your device."),
      el("div", { class: "search" }, icon("search"), search)),
    tabs, grid, empty,
    el("div", { class: "features" },
      feature("shield", "Private", "Everything happens inside your browser. Nothing is uploaded to a server."),
      feature("bolt", "Fast and free", "No limits, no watermarks, no account."),
      feature("offline", "Works offline", "After the first visit you can install it like an app and use it without internet.")));
}
homePage();

// ---------- menu ----------
const menu = $("menu"), actions = $("top-actions");
const dropdowns = [];
const closeMenus = () => dropdowns.forEach((d) => { d.panel.hidden = true; d.button.setAttribute("aria-expanded", "false"); });

function dropdown(label, content, wide = false) {
  const button = el("button", { type: "button", class: "menu-link", "aria-expanded": "false", "aria-haspopup": "true" }, label, icon("chevron"));
  const panel = el("div", { class: `dropdown${wide ? " mega" : ""}`, hidden: true }, content);
  const item = { button, panel };
  button.addEventListener("click", (event) => {
    event.stopPropagation();
    const open = panel.hidden;
    closeMenus();
    panel.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
  });
  panel.addEventListener("click", (event) => { if (event.target.closest("a")) closeMenus(); });
  dropdowns.push(item);
  return el("div", { class: `menu-item${wide ? " static" : ""}${label === "Convert" ? " convert" : ""}` }, button, panel);
}
const toolLink = (tool) => el("a", { href: `#${tool.id}`, "data-page": tool.id },
  el("span", { class: `tile small ${tool.group}` }, icon(tool.icon)), tool.nav);
const column = (title, tools) => el("div", { class: "column" }, el("h4", {}, title), tools.map(toolLink));

menu.append(
  ...["merge", "split", "compress"].map((id) => el("a", { class: "menu-link plain", href: `#${id}`, "data-page": id }, toolById(id).nav.replace(" PDF", " PDF"))),
  dropdown("Convert", el("div", { class: "columns" }, column("Convert", TOOLS.filter((t) => t.group === "convert")))),
  dropdown("All tools", el("div", { class: "columns wide" },
    GROUPS.map(([id, name]) => column(name, TOOLS.filter((t) => t.group === id)))), true));

const themeButton = el("button", { type: "button", id: "theme", class: "icon-button" });
actions.append(
  el("a", { class: "button desktop-link", href: "#desktop" }, icon("desktop"), el("span", {}, "Windows app")),
  el("a", { class: "icon-button", href: "#about", title: "About", "aria-label": "About" }, icon("info")),
  themeButton);
document.addEventListener("click", (event) => { if (!event.target.closest(".menu-item")) closeMenus(); });
document.addEventListener("keydown", (event) => { if (event.key === "Escape") closeMenus(); });

// ---------- navigation ----------
function show(id) {
  closeMenus();
  if (id !== "home" && !pages.has(id)) id = "home";
  const isHome = id === "home";
  const page = pages.get(id);
  const previous = activeId;
  activeId = id;
  home.hidden = !isHome;
  pagesBox.hidden = isHome;
  for (const [key, other] of pages) other.root.hidden = key !== id;
  for (const link of menu.querySelectorAll("a[data-page]")) link.toggleAttribute("aria-current", link.dataset.page === id);
  if (previous !== id) hideStatus();
  const isTool = !!page?.list;
  document.title = isTool ? `${page.tool.title} – ${APP_NAME}` : id === "about" ? `About – ${APP_NAME}` : id === "desktop" ? `Windows app – ${APP_NAME}` : APP_NAME;
  if (isTool) {
    page.slot.append(preview.root);
    page.statusSlot.append(statusBar);
    preview.setAdjustable(!!page.tool.adjust);
    preview.setStamper(page.stamper);
    preview.show(page.list.current);
  }
  if (previous !== id) scrollTo(0, 0);
}
addEventListener("hashchange", () => show(location.hash.slice(1) || "home"));

// ---------- theme and footer ----------
function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  themeButton.replaceChildren(icon(theme === "dark" ? "sun" : "moon"));
  themeButton.title = themeButton.ariaLabel = theme === "dark" ? "Switch to light mode" : "Switch to dark mode";
}
const saved = (() => { try { return localStorage.getItem("theme"); } catch { return null; } })();
setTheme(saved ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
themeButton.addEventListener("click", () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  setTheme(next);
  try { localStorage.setItem("theme", next); } catch { /* private mode */ }
});
$("foot-version").textContent = `Web version ${VERSION}`;
$("foot-dev").textContent = `Developed by ${DEVELOPER}`;

installReporting(() => [...pages.values()].flatMap((page) => page.list?.entries.map((e) => e.file.name) ?? []));
show(location.hash.slice(1) || "home");

// Lets the site work offline once it has been visited (the service worker only caches this site's own files).
if ("serviceWorker" in navigator && location.protocol.startsWith("http")) {
  addEventListener("load", () => navigator.serviceWorker.register("sw.js").catch(() => { /* not important */ }));
}
