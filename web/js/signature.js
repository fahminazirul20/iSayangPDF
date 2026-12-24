// Dialog to add a signature: draw it with the mouse, a finger or a pen, or upload a picture of it.
// The result is always a transparent PNG cut down to its own edges.
import { el } from "./util.js";

const WIDTH = 640, HEIGHT = 240;
const MAX_UPLOAD = 900;          // widest signature picture we keep, in pixels

/** Cut a canvas down to the pixels that are not see-through, and give a PNG data address. */
function trimmed(canvas, pad = 6) {
  const { width, height } = canvas;
  const { data } = canvas.getContext("2d").getImageData(0, 0, width, height);
  let x0 = width, y0 = height, x1 = -1, y1 = -1;
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      if (data[(y * width + x) * 4 + 3] > 8) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
    }
  }
  if (x1 < 0) return null;                                   // nothing visible
  x0 = Math.max(0, x0 - pad); y0 = Math.max(0, y0 - pad); x1 = Math.min(width - 1, x1 + pad); y1 = Math.min(height - 1, y1 + pad);
  const out = document.createElement("canvas");
  out.width = x1 - x0 + 1;
  out.height = y1 - y0 + 1;
  out.getContext("2d").drawImage(canvas, x0, y0, out.width, out.height, 0, 0, out.width, out.height);
  return out.toDataURL("image/png");
}

/**
 * A picture of a signature (photo, scan or PNG) as a transparent PNG data address.
 * With clearWhite, paper and other light pixels become see-through and only the ink stays.
 */
export async function pictureToSignature(file, clearWhite = true) {
  let bitmap;
  try {
    bitmap = await createImageBitmap(file);
  } catch {
    throw new Error("This file cannot be read as a picture. Use a PNG, JPG or WEBP file.");
  }
  const scale = Math.min(1, MAX_UPLOAD / bitmap.width);
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close?.();
  if (clearWhite) {
    const image = ctx.getImageData(0, 0, canvas.width, canvas.height);
    const px = image.data;
    for (let i = 0; i < px.length; i += 4) {
      // How dark is the darkest colour channel? Paper is close to 0, ink is high.
      const ink = 255 - Math.min(px[i], px[i + 1], px[i + 2]);
      const keep = Math.max(0, Math.min(1, (ink - 18) / 70));
      px[i + 3] = Math.round(px[i + 3] * keep);
    }
    ctx.putImageData(image, 0, 0);
  }
  const result = trimmed(canvas, 4);
  if (!result) throw new Error("No signature found in this picture. Try a clearer picture, or turn off the see-through background.");
  return result;
}

class SignatureDialog {
  constructor() {
    this.mode = "draw";
    this.canvas = el("canvas", { class: "signature-canvas", width: WIDTH, height: HEIGHT, "aria-label": "Draw your signature here" });
    this.ctx = this.canvas.getContext("2d", { willReadFrequently: true });
    this.hint = el("p", { class: "signature-hint muted" }, "Draw your signature here");
    this.colour = el("select", { "aria-label": "Pen colour" },
      el("option", { value: "#14213d" }, "Dark blue pen"),
      el("option", { value: "#111111" }, "Black pen"),
      el("option", { value: "#1f4fd8" }, "Blue pen"));
    const button = (text, action, extra = {}) => el("button", { type: "button", onclick: action, ...extra }, text);

    // upload side
    this.picker = el("input", { type: "file", accept: "image/png,image/jpeg,image/webp", hidden: true, "aria-label": "Signature picture" });
    this.picker.addEventListener("change", () => this.pick(this.picker.files[0]));
    this.clearWhite = el("input", { type: "checkbox", id: "sig-clear-white", checked: true });
    this.clearWhite.addEventListener("change", () => this.pick(this.file));
    this.uploaded = el("img", { class: "sig-upload-preview", alt: "Your signature picture", hidden: true });
    this.problem = el("p", { class: "sig-problem", role: "alert", hidden: true });
    this.drop = el("div", { class: "signature-wrap upload-drop" },
      this.uploaded,
      el("div", { class: "upload-empty" },
        el("p", { class: "muted" }, "Take a photo or scan of your signature on white paper, or use a PNG with a see-through background."),
        button("Choose picture…", () => this.picker.click(), { class: "primary" })));
    this.drop.addEventListener("dragover", (event) => event.preventDefault());
    this.drop.addEventListener("drop", (event) => { event.preventDefault(); this.pick(event.dataTransfer.files[0]); });
    this.uploadPane = el("div", { class: "sig-pane", hidden: true },
      this.drop, this.problem,
      el("div", { class: "option check" }, this.clearWhite, el("label", { for: "sig-clear-white" }, "Make the white background see-through")),
      button("Choose another picture…", () => this.picker.click(), { class: "sig-another" }), this.picker);

    this.drawPane = el("div", { class: "sig-pane" },
      el("div", { class: "signature-wrap" }, this.canvas, this.hint),
      el("div", { class: "toolbar" }, button("Clear", () => this.clear()), this.colour));

    this.tabDraw = button("Draw", () => this.setMode("draw"), { role: "tab", "aria-selected": "true" });
    this.tabUpload = button("Upload picture", () => this.setMode("upload"), { role: "tab", "aria-selected": "false" });
    this.use = button("Use signature", () => this.dialog.close("use"), { class: "primary", disabled: true });
    this.dialog = el("dialog", { class: "modal", "aria-label": "Add your signature" },
      el("h2", {}, "Add your signature"),
      el("div", { class: "segmented", role: "tablist" }, this.tabDraw, this.tabUpload),
      this.drawPane, this.uploadPane,
      el("div", { class: "toolbar" }, el("span", { class: "grow" }),
        button("Cancel", () => this.dialog.close("cancel")), this.use));
    document.body.append(this.dialog);

    this.canvas.addEventListener("pointerdown", (event) => this.down(event));
    this.canvas.addEventListener("pointermove", (event) => this.move(event));
    for (const type of ["pointerup", "pointercancel"]) this.canvas.addEventListener(type, () => (this.last = null));
  }

  setMode(mode) {
    this.mode = mode;
    this.drawPane.hidden = mode !== "draw";
    this.uploadPane.hidden = mode !== "upload";
    this.tabDraw.setAttribute("aria-selected", String(mode === "draw"));
    this.tabUpload.setAttribute("aria-selected", String(mode === "upload"));
    this.update();
  }

  update() {
    this.use.disabled = this.mode === "draw" ? !this.drawn : !this.picture;
  }

  async pick(file) {
    if (!file) return;
    this.file = file;
    this.problem.hidden = true;
    try {
      this.picture = await pictureToSignature(file, this.clearWhite.checked);
      this.uploaded.src = this.picture;
      this.uploaded.hidden = false;
      this.drop.classList.add("has-picture");
    } catch (error) {
      this.picture = null;
      this.uploaded.hidden = true;
      this.drop.classList.remove("has-picture");
      this.problem.textContent = error.message;
      this.problem.hidden = false;
    }
    this.picker.value = "";
    this.update();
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
    this.hint.hidden = true;
    this.update();
  }

  clear() {
    this.ctx.clearRect(0, 0, WIDTH, HEIGHT);
    this.drawn = false;
    this.hint.hidden = false;
    this.update();
  }

  reset() {
    this.clear();
    this.picture = null;
    this.file = null;
    this.uploaded.hidden = true;
    this.drop.classList.remove("has-picture");
    this.problem.hidden = true;
    this.setMode("draw");
  }

  ask() {
    this.reset();
    this.dialog.returnValue = "";
    this.dialog.showModal();
    return new Promise((resolve) => {
      this.dialog.addEventListener("close", () => {
        if (this.dialog.returnValue !== "use") return resolve(null);
        resolve(this.mode === "draw" ? (this.drawn ? trimmed(this.canvas) : null) : this.picture);
      }, { once: true });
    });
  }
}

let dialog;
/** Resolves to a PNG data address, or null when cancelled. */
export function askSignature() {
  dialog ??= new SignatureDialog();
  return dialog.ask();
}
