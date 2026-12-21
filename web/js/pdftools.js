// PDF and image operations. pdf-lib writes PDFs; pdf.js draws them.
import { AppError, parseRanges, stem } from "./util.js";

const { PDFDocument, degrees } = PDFLib;

// ---------- crop and rotate settings ----------
// An entry's settings are {all: Adjust|null, pages: {pageIndex: Adjust}}.
// An Adjust is {rotation: 0|90|180|270 (clockwise), crop: [left, top, right, bottom]},
// the crop being fractions of the page as displayed after rotating.
export const FULL = [0, 0, 1, 1];
export const IDENTITY = Object.freeze({ rotation: 0, crop: FULL });

export const isIdentity = (a) =>
  !a || (a.rotation % 360 === 0 && a.crop.every((v, i) => Math.abs(v - FULL[i]) < 0.002));

export const forPage = (settings, index) => settings?.pages?.[index] ?? settings?.all ?? null;

export function rotateCrop(crop, degreesCw) {
  for (let i = 0; i < ((degreesCw / 90) % 4 + 4) % 4; i++) {
    const [l, t, r, b] = crop;
    crop = [1 - b, l, 1 - t, r];
  }
  return crop;
}

/**
 * Where the page really is: its visible size in points as the user sees it (after rotation),
 * and point(x, y) which turns a position measured from the visible top-left corner into PDF coordinates.
 */
export function pageGeometry(page) {
  const { x: x0, y: y0, width: w, height: h } = page.getCropBox();
  const x1 = x0 + w, y1 = y0 + h;
  const turn = ((page.getRotation().angle % 360) + 360) % 360;
  const point = (x, y) => {
    if (turn === 90) return [x0 + y, y0 + x];
    if (turn === 180) return [x1 - x, y0 + y];
    if (turn === 270) return [x1 - y, y1 - x];
    return [x0 + x, y1 - y];
  };
  return { turn, vw: turn % 180 ? h : w, vh: turn % 180 ? w : h, point };
}

function cropPage(page, crop) {
  const { vw, vh, point } = pageGeometry(page);
  const [ax, ay] = point(crop[0] * vw, crop[1] * vh);
  const [bx, by] = point(crop[2] * vw, crop[3] * vh);
  page.setCropBox(Math.min(ax, bx), Math.min(ay, by), Math.abs(bx - ax), Math.abs(by - ay));
}

function adjustPdfPage(page, a) {
  if (a.rotation % 360) page.setRotation(degrees((((page.getRotation().angle + a.rotation) % 360) + 360) % 360));
  if (!isIdentity({ rotation: 0, crop: a.crop })) cropPage(page, a.crop);
}

// ---------- pictures ----------
export const blobOf = (canvas, type, quality) =>
  new Promise((resolve, reject) =>
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("The picture is too large"))), type, quality));

/** Decode a picture upright, on a white background, then rotate and crop it. */
export async function imageToCanvas(file, adjust, maxSide = 8000, background = "#fff") {
  let bitmap;
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    throw new AppError(`${file.name} cannot be read as an image`);
  }
  try {
    const shrink = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
    const w = Math.max(1, Math.round(bitmap.width * shrink)), h = Math.max(1, Math.round(bitmap.height * shrink));
    const turn = (((adjust?.rotation ?? 0) % 360) + 360) % 360;
    const [rw, rh] = turn % 180 ? [h, w] : [w, h];
    const turned = document.createElement("canvas");
    turned.width = rw;
    turned.height = rh;
    const ctx = turned.getContext("2d");
    if (background) {
      ctx.fillStyle = background;
      ctx.fillRect(0, 0, rw, rh);
    }
    ctx.translate(rw / 2, rh / 2);
    ctx.rotate((turn * Math.PI) / 180);
    ctx.drawImage(bitmap, -w / 2, -h / 2, w, h);
    const crop = adjust?.crop ?? FULL;
    if (isIdentity({ rotation: 0, crop })) return turned;
    const x = Math.round(crop[0] * rw), y = Math.round(crop[1] * rh);
    const cw = Math.max(1, Math.round(crop[2] * rw) - x), ch = Math.max(1, Math.round(crop[3] * rh) - y);
    const cropped = document.createElement("canvas");
    cropped.width = cw;
    cropped.height = ch;
    cropped.getContext("2d").drawImage(turned, x, y, cw, ch, 0, 0, cw, ch);
    return cropped;
  } finally {
    bitmap.close();
  }
}

async function addImagePage(out, file, adjust) {
  const canvas = await imageToCanvas(file, adjust);
  // Screenshots and drawings stay sharp as PNG; photos are smaller as JPEG.
  const lossless = /^image\/(png|gif|bmp)$/.test(file.type) || /\.(png|gif|bmp)$/i.test(file.name);
  const blob = await blobOf(canvas, lossless ? "image/png" : "image/jpeg", 0.92);
  const bytes = new Uint8Array(await blob.arrayBuffer());
  const image = lossless ? await out.embedPng(bytes) : await out.embedJpg(bytes);
  const width = (canvas.width * 72) / 150, height = (canvas.height * 72) / 150;
  out.addPage([width, height]).drawImage(image, { x: 0, y: 0, width, height });
}

// ---------- build / split ----------
function isEncrypted(bytes) {
  const data = new Uint8Array(bytes), marker = [..."/Encrypt"].map((c) => c.charCodeAt(0));
  for (let i = data.indexOf(marker[0]); i >= 0 && i < data.length; i = data.indexOf(marker[0], i + 1)) {
    if (marker.every((byte, k) => data[i + k] === byte)) return true;
  }
  return false;
}

export async function loadPdf(bytes, name) {
  try {
    return await PDFDocument.load(bytes);
  } catch (error) {
    // pdf-lib cannot read newer encryption at all, so look for the marker ourselves.
    if (error instanceof PDFLib.EncryptedPDFError || isEncrypted(bytes)) throw new AppError(`${name} is password protected`);
    throw new AppError(`${name} is damaged or is not a PDF file`);
  }
}

/** One PDF from the given entries ({file, kind, adj}), in order. Returns bytes, or null if cancelled. */
export async function buildPdf(entries, ctx, report = true) {
  const out = await PDFDocument.create();
  for (const [number, entry] of entries.entries()) {
    if (ctx?.cancelled) return null;
    if (report) ctx?.progress(number, entries.length, `Adding ${entry.file.name}…`);
    if (entry.kind === "image") {
      await addImagePage(out, entry.file, forPage(entry.adj, 0));
      continue;
    }
    const source = await loadPdf(await entry.file.arrayBuffer(), entry.file.name);
    const copies = await out.copyPages(source, source.getPageIndices());
    copies.forEach((copy, index) => {
      const page = out.addPage(copy);
      const adjust = forPage(entry.adj, index);
      if (adjust) adjustPdfPage(page, adjust);
    });
  }
  return out.save();
}

export async function splitPdf(file, { mode, size, ranges, single }) {
  const source = await loadPdf(await file.arrayBuffer(), file.name);
  const total = source.getPageCount();
  let groups;
  if (mode === "every") groups = Array.from({ length: total }, (_, i) => [i]);
  else if (mode === "chunk") {
    if (!(size >= 1)) throw new AppError("Pages per file must be 1 or more");
    groups = [];
    for (let i = 0; i < total; i += size) {
      groups.push(Array.from({ length: Math.min(size, total - i) }, (_, k) => i + k));
    }
  } else {
    groups = parseRanges(ranges, total);
    if (single) groups = [groups.flat()];
  }
  const folder = `${stem(file.name)}_split`;
  const files = [];
  for (const [number, group] of groups.entries()) {
    const part = await PDFDocument.create();
    for (const page of await part.copyPages(source, group)) part.addPage(page);
    const first = group[0] + 1, last = group[group.length - 1] + 1;
    const label = single && mode === "ranges" ? "selected_pages" : group.length === 1 ? `p${first}` : `p${first}-${last}`;
    const name = `${String(number + 1).padStart(3, "0")}_${stem(file.name)}_${label}.pdf`;
    files.push({ path: `${folder}/${name}`, blob: new Blob([await part.save()], { type: "application/pdf" }) });
  }
  return files;
}

// ---------- pdf.js: preview and PDF -> images ----------
let pdfjs;
async function library() {
  if (!pdfjs) {
    pdfjs = await import("../vendor/pdf.min.mjs");
    pdfjs.GlobalWorkerOptions.workerSrc = new URL("../vendor/pdf.worker.min.mjs", import.meta.url).href;
  }
  return pdfjs;
}

const vendor = (path) => new URL(`../vendor/${path}`, import.meta.url).href;

/** Release a document opened with openPdf. */
export const closePdf = (doc) => doc?.loadingTask.destroy();

export async function openPdf(bytes, name) {
  const lib = await library();
  try {
    // pdf.js takes ownership of the array, so give it a copy.
    return await lib.getDocument({
      data: new Uint8Array(bytes).slice(),
      cMapUrl: vendor("cmaps/"), cMapPacked: true,
      standardFontDataUrl: vendor("standard_fonts/"),
      wasmUrl: vendor("wasm/"), iccUrl: vendor("iccs/"),
      isEvalSupported: false,
    }).promise;
  } catch (error) {
    if (error?.name === "PasswordException") throw new AppError(`${name} is password protected`);
    throw new AppError(`${name} is damaged or is not a PDF file`);
  }
}

export async function drawPage(doc, index, scale, canvas) {
  const page = await doc.getPage(index + 1);
  const viewport = page.getViewport({ scale });
  canvas.width = Math.max(1, Math.floor(viewport.width));
  canvas.height = Math.max(1, Math.floor(viewport.height));
  const context = canvas.getContext("2d");
  context.fillStyle = "#fff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  await page.render({ canvasContext: context, viewport, canvas }).promise;
  page.cleanup();
  return canvas;
}

/** Scale that gives the wanted resolution but never a canvas browsers cannot make. */
export const safeScale = (page, dpi) => {
  const [x0, y0, x1, y1] = page.view;
  return Math.min(dpi / 72, 8000 / Math.max(x1 - x0, y1 - y0));
};

const FORMATS = { PNG: ["image/png", ".png"], JPG: ["image/jpeg", ".jpg"], WEBP: ["image/webp", ".webp"] };

export async function pdfToImages(file, { format, dpi }, ctx) {
  const doc = await openPdf(await file.arrayBuffer(), file.name);
  const [type, suffix] = FORMATS[format];
  const folder = `${stem(file.name)}_images`;
  const width = Math.max(3, String(doc.numPages).length);
  const files = [];
  try {
    for (let i = 0; i < doc.numPages; i++) {
      if (ctx.cancelled) break;
      ctx.progress(i, doc.numPages, `${file.name}: page ${i + 1} of ${doc.numPages}`);
      const canvas = document.createElement("canvas");
      await drawPage(doc, i, safeScale(await doc.getPage(i + 1), dpi), canvas);
      const blob = await blobOf(canvas, type, 0.92);
      files.push({ path: `${folder}/${stem(file.name)}_page_${String(i + 1).padStart(width, "0")}${suffix}`, blob });
      canvas.width = canvas.height = 0;     // free the memory now
    }
  } finally {
    closePdf(doc);
  }
  return files;
}

export async function pdfToPptx(file, ctx) {
  const doc = await openPdf(await file.arrayBuffer(), file.name);
  try {
    const first = await doc.getPage(1);
    const [x0, y0, x1, y1] = first.view;
    let w = x1 - x0, h = y1 - y0;
    // PowerPoint only allows slide sides between 1 and 56 inches.
    const fit = Math.max(Math.min(1, (56 * 72) / Math.max(w, h)), 72 / Math.min(w, h));
    const slideW = (w * fit) / 72, slideH = (h * fit) / 72;
    const deck = new PptxGenJS();
    deck.defineLayout({ name: "PDF", width: slideW, height: slideH });
    deck.layout = "PDF";
    for (let i = 0; i < doc.numPages; i++) {
      if (ctx.cancelled) return null;
      ctx.progress(i, doc.numPages, `${file.name}: page ${i + 1} of ${doc.numPages}`);
      const canvas = document.createElement("canvas");
      await drawPage(doc, i, safeScale(await doc.getPage(i + 1), 150), canvas);
      const scale = Math.min(slideW / canvas.width, slideH / canvas.height);
      const iw = canvas.width * scale, ih = canvas.height * scale;
      deck.addSlide().addImage({
        data: canvas.toDataURL("image/jpeg", 0.92),
        x: (slideW - iw) / 2, y: (slideH - ih) / 2, w: iw, h: ih,
      });
      canvas.width = canvas.height = 0;
    }
    return await deck.write({ outputType: "blob" });
  } finally {
    closePdf(doc);
  }
}
