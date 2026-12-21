// The preview panel on the right.
import { askCrop } from "./crop.js";
import { buildPdf, closePdf, drawPage, forPage, imageToCanvas, isIdentity, openPdf } from "./pdftools.js";
import { el, icon, sizeText } from "./util.js";

export class Preview {
  /** onAdjusted(entry) is called after the user crops or rotates a file. */
  constructor({ onAdjusted }) {
    this.onAdjusted = onAdjusted;
    this.entry = null;
    this.doc = null;            // pdf.js document of what is shown (with crop settings applied)
    this.page = 0;
    this.pages = 0;
    this.zoom = 1;
    this.canAdjust = false;
    this.token = 0;

    this.title = el("h2", { class: "preview-title" }, "Preview");
    this.info = el("span", { class: "muted" });
    this.adjustButton = el("button", { type: "button", hidden: true, onclick: () => this.adjust() }, icon("scissors"), "Adjust / Crop");
    this.canvas = el("canvas", { class: "preview-canvas", hidden: true });
    this.message = el("p", { class: "message muted" });
    this.wrap = el("div", { class: "canvas-wrap" }, this.message, this.canvas);
    this.counter = el("span", { class: "counter muted" });
    this.previous = el("button", { type: "button", title: "Previous page", onclick: () => this.turn(-1) }, "‹");
    this.next = el("button", { type: "button", title: "Next page", onclick: () => this.turn(1) }, "›");
    this.smaller = el("button", { type: "button", title: "Zoom out", onclick: () => this.scale(1 / 1.25) }, "−");
    this.bigger = el("button", { type: "button", title: "Zoom in", onclick: () => this.scale(1.25) }, "+");

    this.root = el("section", { class: "card preview", "aria-label": "Preview" },
      this.title,
      el("div", { class: "row between" }, this.info, this.adjustButton),
      this.wrap,
      el("div", { class: "toolbar" }, this.previous, this.counter, this.next, this.smaller, this.bigger));

    new ResizeObserver(() => { clearTimeout(this.timer); this.timer = setTimeout(() => this.render(), 120); }).observe(this.wrap);
    this.clear();
  }

  setAdjustable(on) { this.canAdjust = on; this.adjustButton.hidden = !on || !this.entry; }

  clear(text = "Select a file to see it here") {
    this.token++;
    this.releaseDocument();
    this.entry = null;
    this.title.textContent = "Preview";
    this.info.textContent = "";
    this.adjustButton.hidden = true;
    this.showMessage(text);
  }

  showMessage(text) {
    this.message.textContent = text;
    this.message.hidden = false;
    this.canvas.hidden = true;
    this.counter.textContent = "";
    for (const button of [this.previous, this.next, this.smaller, this.bigger]) button.disabled = true;
  }

  releaseDocument() {
    closePdf(this.doc);
    this.doc = null;
    this.image = null;
    this.pages = 0;
  }

  async show(entry) {
    if (!entry) return this.clear();
    const token = ++this.token;
    this.releaseDocument();
    this.entry = entry;
    this.page = 0;
    this.zoom = 1;
    this.title.textContent = entry.file.name;
    this.info.textContent = sizeText(entry.file.size);
    this.adjustButton.hidden = !this.canAdjust;
    this.showMessage("Loading…");
    try {
      if (entry.kind === "pdf") {
        const bytes = entry.adj ? await buildPdf([entry]) : await entry.file.arrayBuffer();
        const doc = await openPdf(bytes, entry.file.name);
        if (token !== this.token) return closePdf(doc);
        this.doc = doc;
        this.pages = doc.numPages;
      } else {
        this.image = await imageToCanvas(entry.file, forPage(entry.adj, 0), 3000);
        if (token !== this.token) return;
        this.info.textContent = `${sizeText(entry.file.size)}  ·  ${this.image.width} × ${this.image.height} px`;
      }
      await this.render();
    } catch (error) {
      if (token === this.token) this.showMessage(error.message || "This file cannot be previewed");
    }
  }

  turn(step) { this.page = Math.max(0, Math.min(this.pages - 1, this.page + step)); this.render(); }
  scale(factor) { this.zoom = Math.max(0.4, Math.min(4, this.zoom * factor)); this.render(); }

  async render() {
    if (!this.entry || (!this.doc && !this.image) || this.wrap.clientWidth < 50) return;
    const token = this.token, ratio = window.devicePixelRatio || 1;
    const cssWidth = Math.max(120, this.wrap.clientWidth - 24) * this.zoom;
    try {
      if (this.doc) {
        const page = await this.doc.getPage(this.page + 1);
        const scale = (cssWidth / page.getViewport({ scale: 1 }).width) * ratio;
        const canvas = document.createElement("canvas");
        await drawPage(this.doc, this.page, scale, canvas);
        if (token !== this.token) return;
        this.canvas.width = canvas.width;
        this.canvas.height = canvas.height;
        this.canvas.getContext("2d").drawImage(canvas, 0, 0);
        this.counter.textContent = `Page ${this.page + 1} of ${this.pages}`;
      } else {
        const width = Math.min(this.image.width, Math.round(cssWidth * ratio));
        this.canvas.width = width;
        this.canvas.height = Math.max(1, Math.round((width * this.image.height) / this.image.width));
        const ctx = this.canvas.getContext("2d");
        ctx.imageSmoothingQuality = "high";
        ctx.drawImage(this.image, 0, 0, this.canvas.width, this.canvas.height);
        this.counter.textContent = `${Math.round(this.zoom * 100)}%`;
      }
      this.canvas.style.width = `${this.canvas.width / ratio}px`;
      this.message.hidden = true;
      this.canvas.hidden = false;
      this.previous.disabled = !this.doc || this.page === 0;
      this.next.disabled = !this.doc || this.page >= this.pages - 1;
      this.smaller.disabled = this.bigger.disabled = false;
    } catch (error) {
      if (token === this.token) this.showMessage("This page cannot be shown");
    }
  }

  // ----- crop and rotate -----
  async adjust() {
    const entry = this.entry;
    if (!entry) return;
    let source, pages = 1, page = 0, doc;
    try {
      if (entry.kind === "pdf") {
        // The dialog always starts from the original page, not the cropped copy.
        page = this.page;
        doc = await openPdf(await entry.file.arrayBuffer(), entry.file.name);
        pages = doc.numPages;
        const first = await doc.getPage(page + 1);
        const [x0, y0, x1, y1] = first.view;
        source = await drawPage(doc, page, 1400 / Math.max(x1 - x0, y1 - y0), document.createElement("canvas"));
      } else {
        source = await imageToCanvas(entry.file, null, 1400);
      }
    } catch (error) {
      return this.showMessage(error.message || "This page cannot be adjusted");
    } finally {
      closePdf(doc);
    }
    const settings = entry.adj;
    const result = await askCrop({
      source, pages, adjust: forPage(settings, page),
      applyAll: !settings || Object.keys(settings.pages).length === 0,
    });
    if (!result) return;
    this.apply(entry, page, result.adjust, result.all);
    this.onAdjusted?.(entry);
    if (this.entry === entry) this.show(entry);
  }

  apply(entry, page, adjust, all) {
    const own = all ? { all: adjust, pages: {} }
      : { all: entry.adj?.all ?? null, pages: { ...(entry.adj?.pages ?? {}), [page]: adjust } };
    entry.adj = [own.all, ...Object.values(own.pages)].every(isIdentity) ? null : own;
  }
}
