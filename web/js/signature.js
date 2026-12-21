// Dialog to draw a signature with the mouse, a finger or a pen. The result is a transparent PNG.
import { el } from "./util.js";

const WIDTH = 640, HEIGHT = 240;

class SignatureDialog {
  constructor() {
    this.canvas = el("canvas", { class: "signature-canvas", width: WIDTH, height: HEIGHT, "aria-label": "Draw your signature here" });
    this.ctx = this.canvas.getContext("2d");
    this.hint = el("p", { class: "signature-hint muted" }, "Draw your signature here");
    this.colour = el("select", { "aria-label": "Pen colour" },
      el("option", { value: "#14213d" }, "Dark blue pen"),
      el("option", { value: "#111111" }, "Black pen"),
      el("option", { value: "#1f4fd8" }, "Blue pen"));
    const button = (text, action, extra = {}) => el("button", { type: "button", onclick: action, ...extra }, text);
    this.use = button("Use signature", () => this.dialog.close("use"), { class: "primary", disabled: true });
    this.dialog = el("dialog", { class: "modal", "aria-label": "Draw your signature" },
      el("h2", {}, "Draw your signature"),
      el("div", { class: "signature-wrap" }, this.canvas, this.hint),
      el("div", { class: "toolbar" },
        button("Clear", () => this.clear()), this.colour,
        el("span", { class: "grow" }),
        button("Cancel", () => this.dialog.close("cancel")), this.use));
    document.body.append(this.dialog);

    this.canvas.addEventListener("pointerdown", (event) => this.down(event));
    this.canvas.addEventListener("pointermove", (event) => this.move(event));
    for (const type of ["pointerup", "pointercancel"]) this.canvas.addEventListener(type, () => (this.last = null));
  }

  point(event) {
    const box = this.canvas.getBoundingClientRect();
    return [((event.clientX - box.left) * WIDTH) / box.width, ((event.clientY - box.top) * HEIGHT) / box.height];
  }

  down(event) {
    this.canvas.setPointerCapture(event.pointerId);
    this.last = this.point(event);
    this.line(this.last, this.last);
  }

  move(event) {
    if (!this.last) return;
    const now = this.point(event);
    this.line(this.last, now);
    this.last = now;
  }

  line(from, to) {
    const ctx = this.ctx;
    ctx.strokeStyle = this.colour.value;
    ctx.lineWidth = 4;
    ctx.lineCap = ctx.lineJoin = "round";
    ctx.beginPath();
    ctx.moveTo(...from);
    ctx.lineTo(...to);
    ctx.stroke();
    this.drawn = true;
    this.use.disabled = false;
    this.hint.hidden = true;
  }

  clear() {
    this.ctx.clearRect(0, 0, WIDTH, HEIGHT);
    this.drawn = false;
    this.use.disabled = true;
    this.hint.hidden = false;
  }

  /** The drawing cut down to its own edges, as a PNG data address. */
  result() {
    const { data } = this.ctx.getImageData(0, 0, WIDTH, HEIGHT);
    let x0 = WIDTH, y0 = HEIGHT, x1 = 0, y1 = 0;
    for (let y = 0; y < HEIGHT; y++) {
      for (let x = 0; x < WIDTH; x++) {
        if (data[(y * WIDTH + x) * 4 + 3] > 0) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
      }
    }
    const pad = 6;
    x0 = Math.max(0, x0 - pad); y0 = Math.max(0, y0 - pad); x1 = Math.min(WIDTH - 1, x1 + pad); y1 = Math.min(HEIGHT - 1, y1 + pad);
    const out = document.createElement("canvas");
    out.width = x1 - x0 + 1;
    out.height = y1 - y0 + 1;
    out.getContext("2d").drawImage(this.canvas, x0, y0, out.width, out.height, 0, 0, out.width, out.height);
    return out.toDataURL("image/png");
  }

  ask() {
    this.clear();
    this.dialog.returnValue = "";
    this.dialog.showModal();
    return new Promise((resolve) => {
      this.dialog.addEventListener("close", () => resolve(this.dialog.returnValue === "use" && this.drawn ? this.result() : null), { once: true });
    });
  }
}

let dialog;
/** Resolves to a PNG data address, or null when cancelled. */
export function askSignature() {
  dialog ??= new SignatureDialog();
  return dialog.ask();
}
