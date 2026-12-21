// Dialog to rotate and crop one page or picture.
import { FULL, rotateCrop } from "./pdftools.js";
import { el } from "./util.js";

const MIN_SIZE = 0.03;      // smallest crop box, as a fraction of the page
const GRAB = 14;            // pixels around an edge that count as touching it

const CURSORS = { l: "ew-resize", r: "ew-resize", t: "ns-resize", b: "ns-resize", lt: "nwse-resize",
  rb: "nwse-resize", rt: "nesw-resize", lb: "nesw-resize", move: "move" };

class CropDialog {
  constructor() {
    this.canvas = el("canvas", { class: "crop-canvas" });
    this.all = el("input", { type: "checkbox", id: "crop-all" });
    this.allLabel = el("label", { for: "crop-all" });
    this.allRow = el("div", { class: "row" }, this.all, this.allLabel);
    const button = (text, action, extra = {}) => el("button", { type: "button", onclick: action, ...extra }, text);
    this.dialog = el("dialog", { class: "modal", "aria-label": "Adjust and crop" },
      el("p", { class: "muted" }, "Drag on the page to choose the area to keep. Drag the handles to fine tune it."),
      el("div", { class: "crop-wrap" }, this.canvas),
      this.allRow,
      el("div", { class: "toolbar" },
        button("↺ Rotate left", () => this.rotate(-90)),
        button("↻ Rotate right", () => this.rotate(90)),
        button("Reset", () => this.reset()),
        el("span", { class: "grow" }),
        button("Cancel", () => this.dialog.close("cancel")),
        button("Apply", () => this.dialog.close("apply"), { class: "primary" })));
    document.body.append(this.dialog);
    this.wrap = this.canvas.parentElement;

    this.canvas.addEventListener("pointerdown", (event) => this.down(event));
    this.canvas.addEventListener("pointermove", (event) => this.move(event));
    this.canvas.addEventListener("pointerup", () => (this.drag = null));
    this.canvas.addEventListener("pointercancel", () => (this.drag = null));
    window.addEventListener("resize", () => this.dialog.open && this.fit());
  }

  open({ source, adjust, pages, applyAll }) {
    this.source = source;
    this.rotation = (((adjust?.rotation ?? 0) % 360) + 360) % 360;
    this.crop = [...(adjust?.crop ?? FULL)];
    this.drag = null;
    this.all.checked = applyAll;
    this.allLabel.textContent = `Apply to all ${pages} pages`;
    this.allRow.hidden = pages < 2;
    this.dialog.returnValue = "";
    this.dialog.showModal();
    this.fit();
    return new Promise((resolve) => {
      this.dialog.addEventListener("close", () => {
        resolve(this.dialog.returnValue === "apply" ? { adjust: this.value(), all: this.all.checked || pages < 2 } : null);
      }, { once: true });
    });
  }

  value() {
    const crop = this.crop.map((v) => Math.round(v * 1e4) / 1e4);
    return { rotation: this.rotation, crop: crop.every((v, i) => Math.abs(v - FULL[i]) < 0.002) ? [...FULL] : crop };
  }

  rotate(degrees) {
    this.rotation = (this.rotation + degrees + 360) % 360;
    this.crop = rotateCrop(this.crop, (degrees + 360) % 360);
    this.draw();
  }

  reset() { this.rotation = 0; this.crop = [...FULL]; this.draw(); }

  // ----- geometry (all in CSS pixels) -----
  fit() {
    const box = this.wrap.getBoundingClientRect();
    this.ratio = window.devicePixelRatio || 1;
    this.width = Math.max(200, Math.floor(box.width));
    this.height = Math.max(200, Math.floor(box.height));
    this.canvas.width = this.width * this.ratio;
    this.canvas.height = this.height * this.ratio;
    this.canvas.style.width = `${this.width}px`;
    this.canvas.style.height = `${this.height}px`;
    this.draw();
  }

  get turned() { return this.rotation % 180 ? [this.source.height, this.source.width] : [this.source.width, this.source.height]; }

  pageRect() {
    const [w, h] = this.turned;
    const scale = Math.min((this.width - 24) / w, (this.height - 24) / h);
    return { x: (this.width - w * scale) / 2, y: (this.height - h * scale) / 2, w: w * scale, h: h * scale };
  }

  cropRect() {
    const p = this.pageRect(), [l, t, r, b] = this.crop;
    return { x: p.x + l * p.w, y: p.y + t * p.h, w: (r - l) * p.w, h: (b - t) * p.h };
  }

  fraction(event) {
    const bounds = this.canvas.getBoundingClientRect(), p = this.pageRect();
    const px = event.clientX - bounds.left, py = event.clientY - bounds.top;
    return [Math.min(1, Math.max(0, (px - p.x) / p.w)), Math.min(1, Math.max(0, (py - p.y) / p.h))];
  }

  hit(event) {
    const bounds = this.canvas.getBoundingClientRect(), b = this.cropRect();
    const x = event.clientX - bounds.left, y = event.clientY - bounds.top;
    if (x < b.x - GRAB || x > b.x + b.w + GRAB || y < b.y - GRAB || y > b.y + b.h + GRAB) return "";
    let edges = "";
    if (Math.abs(x - b.x) <= GRAB) edges += "l"; else if (Math.abs(x - b.x - b.w) <= GRAB) edges += "r";
    if (Math.abs(y - b.y) <= GRAB) edges += "t"; else if (Math.abs(y - b.y - b.h) <= GRAB) edges += "b";
    if (edges) return edges;
    // A box covering the whole page cannot move, so dragging inside draws a new one.
    return this.crop.every((v, i) => v === FULL[i]) ? "" : "move";
  }

  // ----- pointer -----
  down(event) {
    if (event.button !== 0) return;
    this.canvas.setPointerCapture(event.pointerId);
    this.drag = { mode: this.hit(event) || "new", start: this.fraction(event), crop: [...this.crop] };
  }

  move(event) {
    if (!this.drag) {
      this.canvas.style.cursor = CURSORS[this.hit(event)] ?? "crosshair";
      return;
    }
    const { mode, start: [sx, sy], crop: [left, top, right, bottom] } = this.drag;
    const [x, y] = this.fraction(event);
    if (mode === "new") {
      if (Math.abs(x - sx) >= MIN_SIZE && Math.abs(y - sy) >= MIN_SIZE) {
        this.crop = [Math.min(x, sx), Math.min(y, sy), Math.max(x, sx), Math.max(y, sy)];
      }
    } else if (mode === "move") {
      const dx = Math.min(1 - right, Math.max(-left, x - sx)), dy = Math.min(1 - bottom, Math.max(-top, y - sy));
      this.crop = [left + dx, top + dy, right + dx, bottom + dy];
    } else {
      let [l, t, r, b] = [left, top, right, bottom];
      if (mode.includes("l")) l = Math.min(x, r - MIN_SIZE);
      if (mode.includes("r")) r = Math.max(x, l + MIN_SIZE);
      if (mode.includes("t")) t = Math.min(y, b - MIN_SIZE);
      if (mode.includes("b")) b = Math.max(y, t + MIN_SIZE);
      this.crop = [l, t, r, b];
    }
    this.draw();
  }

  draw() {
    const ctx = this.canvas.getContext("2d");
    ctx.setTransform(this.ratio, 0, 0, this.ratio, 0, 0);
    ctx.clearRect(0, 0, this.width, this.height);
    const p = this.pageRect();
    ctx.save();
    ctx.translate(p.x + p.w / 2, p.y + p.h / 2);
    ctx.rotate((this.rotation * Math.PI) / 180);
    const scale = p.w / this.turned[0];
    ctx.drawImage(this.source, (-this.source.width * scale) / 2, (-this.source.height * scale) / 2,
      this.source.width * scale, this.source.height * scale);
    ctx.restore();
    const b = this.cropRect();
    ctx.fillStyle = "rgba(0,0,0,0.5)";
    ctx.beginPath();
    ctx.rect(p.x, p.y, p.w, p.h);
    ctx.rect(b.x, b.y, b.w, b.h);
    ctx.fill("evenodd");
    ctx.strokeStyle = "#7c7cf0";
    ctx.lineWidth = 2;
    ctx.strokeRect(b.x, b.y, b.w, b.h);
    ctx.fillStyle = "#7c7cf0";
    for (const x of [b.x, b.x + b.w / 2, b.x + b.w]) {
      for (const y of [b.y, b.y + b.h / 2, b.y + b.h]) {
        if (x !== b.x + b.w / 2 || y !== b.y + b.h / 2) ctx.fillRect(x - 4, y - 4, 8, 8);
      }
    }
  }
}

let dialog;
/** Resolves to {adjust, all} when applied, or null when cancelled. */
export function askCrop(options) {
  dialog ??= new CropDialog();
  return dialog.open(options);
}
