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
    this.expanded = false;
    this.expandButton = el("button", { type: "button", class: "expand-button", onclick: () => this.expand(!this.expanded) }, "Enlarge");
    this.canvas = el("canvas", { class: "preview-canvas" });
    this.stampLayer = el("div", { class: "stamp-layer", hidden: true });
    this.holder = el("div", { class: "page-holder", hidden: true }, this.canvas, this.stampLayer);
    this.message = el("p", { class: "message muted" });
    this.wrap = el("div", { class: "canvas-wrap" }, this.message, this.holder);
    this.stamper = null;        // set while a tool wants the user to place a picture on the page (Sign PDF)
    this.lastStampWidth = 0.25;
    this.stampHint = el("span", { class: "muted grow" });
    this.stampAll = el("button", { type: "button", onclick: () => this.stampEverywhere() }, "Same place on every page");
    this.stampRemove = el("button", { type: "button", onclick: () => this.removeStamp(this.page) }, "Remove from this page");
    this.stampAdd = el("button", { type: "button", class: "primary", onclick: () => this.stamper?.add?.() }, "Add signature");
    this.stampBar = el("div", { class: "stamp-bar", hidden: true }, this.stampHint, el("div", { class: "row" }, this.stampAdd, this.stampAll, this.stampRemove));
    this.counter = el("span", { class: "counter muted" });
    this.previous = el("button", { type: "button", title: "Previous page", onclick: () => this.turn(-1) }, "‹");
    this.next = el("button", { type: "button", title: "Next page", onclick: () => this.turn(1) }, "›");
    this.smaller = el("button", { type: "button", title: "Zoom out", onclick: () => this.scale(1 / 1.25) }, "−");
    this.bigger = el("button", { type: "button", title: "Zoom in", onclick: () => this.scale(1.25) }, "+");
    this.fit = el("button", { type: "button", class: "zoom-level", title: "Zoom: click to fit the page again", onclick: () => this.setZoom(1) }, "100%");

    this.root = el("section", { class: "card preview", "aria-label": "Preview" },
      this.title,
      el("div", { class: "row between" }, this.info, el("div", { class: "row" }, this.expandButton, this.adjustButton)),
      this.stampBar,
      this.wrap,
      el("div", { class: "toolbar" }, this.previous, this.counter, this.next, this.smaller, this.fit, this.bigger));

    // Ctrl + mouse wheel (or a pinch on a trackpad) zooms in and out
    this.wrap.addEventListener("wheel", (event) => {
      if (!(event.ctrlKey || event.metaKey) || this.holder.hidden) return;
      event.preventDefault();
      this.setZoom(this.zoom * (event.deltaY < 0 ? 1.15 : 1 / 1.15), { x: event.clientX, y: event.clientY });
    }, { passive: false });

    new ResizeObserver(() => { clearTimeout(this.timer); this.timer = setTimeout(() => this.render(), 120); }).observe(this.wrap);
    this.clear();
  }

  setAdjustable(on) { this.canAdjust = on; this.adjustButton.hidden = !on || !this.entry; }

  clear(text = "Select a file to see it here") {
    if (this.expanded) this.expand(false);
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
    this.holder.hidden = true;
    this.updateStamps();
    this.counter.textContent = "";
    for (const button of [this.previous, this.next, this.smaller, this.fit, this.bigger]) button.disabled = true;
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

  /** Large view: the preview fills the window, so a page is easier to read and to place a signature on. */
  expand(on) {
    this.expanded = on;
    this.root.classList.toggle("expanded", on);
    document.body.classList.toggle("preview-open", on);
    this.expandButton.textContent = on ? "Close large view" : "Enlarge";
    this.zoom = 1;
    if (on) {
      this.onKey ??= (event) => { if (event.key === "Escape" && this.expanded) { event.stopPropagation(); this.expand(false); } };
      document.addEventListener("keydown", this.onKey, true);
    } else if (this.onKey) {
      document.removeEventListener("keydown", this.onKey, true);
    }
    this.render();
  }

  turn(step) { this.page = Math.max(0, Math.min(this.pages - 1, this.page + step)); this.render(); }
  scale(factor) { this.setZoom(this.zoom * factor); }

  /** Zoom (1 = the page fits the window), keeping the part you are looking at in view. */
  setZoom(zoom, around) {
    const next = Math.max(0.4, Math.min(6, zoom));
    if (Math.abs(next - this.zoom) < 0.001) return;
    const wrap = this.wrap, box = wrap.getBoundingClientRect();
    const px = around ? around.x - box.left : wrap.clientWidth / 2, py = around ? around.y - box.top : wrap.clientHeight / 2;
    // the point of the page under (px, py), as a fraction of the page, stays under it
    this.anchor = { fx: (wrap.scrollLeft + px) / Math.max(1, wrap.scrollWidth), fy: (wrap.scrollTop + py) / Math.max(1, wrap.scrollHeight), px, py };
    this.zoom = next;
    this.render();
  }

  async render() {
    if (!this.entry || (!this.doc && !this.image) || this.wrap.clientWidth < 50) return;
    const token = this.token, ratio = window.devicePixelRatio || 1;
    let cssWidth = Math.max(120, this.wrap.clientWidth - 24) * this.zoom;
    try {
      if (this.doc) {
        const page = await this.doc.getPage(this.page + 1);
        const natural = page.getViewport({ scale: 1 });
        // In the large view the whole page fits on the screen (zoom + and - then work from there).
        if (this.expanded) cssWidth = Math.min(cssWidth, Math.max(120, this.wrap.clientHeight - 24) * (natural.width / natural.height) * this.zoom);
        const scale = (cssWidth / natural.width) * ratio;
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
        this.counter.textContent = "Picture";
      }
      this.canvas.style.width = `${this.canvas.width / ratio}px`;
      this.holder.style.width = this.canvas.style.width;
      this.message.hidden = true;
      this.holder.hidden = false;
      this.previous.disabled = !this.doc || this.page === 0;
      this.next.disabled = !this.doc || this.page >= this.pages - 1;
      this.smaller.disabled = this.bigger.disabled = this.fit.disabled = false;
      this.fit.textContent = `${Math.round(this.zoom * 100)}%`;
      if (this.anchor) {                                   // keep the zoomed spot where it was
        const { fx, fy, px, py } = this.anchor;
        this.wrap.scrollLeft = fx * this.wrap.scrollWidth - px;
        this.wrap.scrollTop = fy * this.wrap.scrollHeight - py;
        this.anchor = null;
      }
      this.updateStamps();
    } catch (error) {
      if (token === this.token) this.showMessage("This page cannot be shown");
    }
  }

  // ----- placing a picture (signature) on the page -----
  /** stamper: { signature() -> PNG data address or null, changed() }, or null to switch it off. */
  setStamper(stamper) { this.stamper = stamper; this.updateStamps(); }

  stampsOf(entry = this.entry) { return (entry.stamps ??= new Map()); }

  async updateStamps() {
    const token = ++this.stampToken || (this.stampToken = 1);
    const entry = this.entry;
    const active = !!this.stamper && !!entry && entry.kind === "pdf";
    this.stampBar.hidden = !active;
    this.stampLayer.replaceChildren();
    this.stampLayer.hidden = true;
    if (!active) return;
    const signature = this.stamper.signature();
    const count = this.stampsOf(entry).size;
    this.stampAll.disabled = this.stampRemove.disabled = true;
    this.stampAdd.hidden = !!signature;
    this.stampAll.hidden = this.stampRemove.hidden = !signature;
    if (!signature) {
      this.stampHint.textContent = "Add your signature first, then click the page to place it.";
      return;
    }
    if (this.holder.hidden) return;
    if (this.signatureSource !== signature) {
      this.signatureSource = signature;
      this.signatureRatio = await new Promise((resolve) => {
        const image = new Image();
        image.onload = () => resolve(image.naturalHeight / image.naturalWidth);
        image.onerror = () => resolve(0.4);
        image.src = signature;
      });
      if (token !== this.stampToken) return;
    }
    const stamp = this.stampsOf(entry).get(this.page);
    this.stampHint.textContent = stamp
      ? `Drag the signature to move it, drag its corner to resize.  Signed ${count} of ${this.pages} page${this.pages === 1 ? "" : "s"}.`
      : `Click the page where the signature should go.${count ? `  Signed ${count} of ${this.pages} pages.` : ""}`;
    this.stampAll.disabled = this.stampRemove.disabled = !stamp;
    this.stampLayer.hidden = false;
    this.stampLayer.onclick = (event) => { if (event.target === this.stampLayer) this.placeStamp(event); };
    if (stamp) this.stampLayer.append(this.stampBox(stamp, signature));
  }

  /** Fraction of the page height taken by a stamp of this width. */
  stampHeight(width) {
    const box = this.holder.getBoundingClientRect();
    return (width * box.width * this.signatureRatio) / (box.height || 1);
  }

  placeStamp(event) {
    const box = this.holder.getBoundingClientRect();
    const w = this.lastStampWidth, h = this.stampHeight(w);
    const x = Math.min(1 - w, Math.max(0, (event.clientX - box.left) / box.width - w / 2));
    const y = Math.min(1 - h, Math.max(0, (event.clientY - box.top) / box.height - h / 2));
    this.stampsOf().set(this.page, { x, y, w });
    this.stampChanged();
  }

  removeStamp(page) { this.stampsOf().delete(page); this.stampChanged(); }

  stampEverywhere() {
    const stamp = this.stampsOf().get(this.page);
    if (!stamp) return;
    for (let page = 0; page < this.pages; page++) this.stampsOf().set(page, { ...stamp });
    this.stampChanged();
  }

  stampChanged() { this.updateStamps(); this.stamper?.changed(); }

  stampBox(stamp, signature) {
    const image = el("img", { src: signature, alt: "Your signature", draggable: false });
    const remove = el("button", { type: "button", class: "stamp-remove", title: "Remove from this page", "aria-label": "Remove signature from this page",
      onclick: (event) => { event.stopPropagation(); this.removeStamp(this.page); } }, "×");
    const handle = el("span", { class: "stamp-handle", title: "Drag to resize" });
    const box = el("div", { class: "stamp", tabindex: 0, role: "img", "aria-label": "Signature position. Use arrow keys to move, plus and minus to resize, Delete to remove." },
      image, remove, handle);
    const layout = () => {
      box.style.left = `${stamp.x * 100}%`;
      box.style.top = `${stamp.y * 100}%`;
      box.style.width = `${stamp.w * 100}%`;
    };
    const fit = () => {                                   // keep the whole picture on the page
      stamp.w = Math.min(1, Math.max(0.05, stamp.w));
      const h = this.stampHeight(stamp.w);
      stamp.x = Math.min(1 - stamp.w, Math.max(0, stamp.x));
      stamp.y = Math.min(Math.max(0, 1 - h), Math.max(0, stamp.y));
    };
    const drag = (event, move) => {
      event.preventDefault();
      event.stopPropagation();
      const area = this.holder.getBoundingClientRect(), from = { x: stamp.x, y: stamp.y, w: stamp.w };
      const startX = event.clientX, startY = event.clientY;
      const target = event.currentTarget;
      target.setPointerCapture(event.pointerId);
      const onMove = (e) => { move((e.clientX - startX) / area.width, (e.clientY - startY) / area.height, from); fit(); layout(); };
      const onUp = () => {
        target.removeEventListener("pointermove", onMove);
        target.removeEventListener("pointerup", onUp);
        target.removeEventListener("pointercancel", onUp);
        this.lastStampWidth = stamp.w;
        this.stamper?.changed();
      };
      target.addEventListener("pointermove", onMove);
      target.addEventListener("pointerup", onUp);
      target.addEventListener("pointercancel", onUp);
    };
    box.addEventListener("pointerdown", (event) => {
      if (event.target === remove || event.target === handle) return;
      drag(event, (dx, dy, from) => { stamp.x = from.x + dx; stamp.y = from.y + dy; });
    });
    handle.addEventListener("pointerdown", (event) => drag(event, (dx, _dy, from) => { stamp.w = from.w + dx; }));
    box.addEventListener("keydown", (event) => {
      const step = event.shiftKey ? 0.05 : 0.01;
      const moves = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
      if (event.key in moves) { stamp.x += moves[event.key][0]; stamp.y += moves[event.key][1]; }
      else if (event.key === "+" || event.key === "=") stamp.w += 0.02;
      else if (event.key === "-") stamp.w -= 0.02;
      else if (event.key === "Delete" || event.key === "Backspace") { this.removeStamp(this.page); return; }
      else return;
      event.preventDefault();
      fit(); layout();
      this.lastStampWidth = stamp.w;
      this.stamper?.changed();
    });
    fit();
    layout();
    return box;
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
