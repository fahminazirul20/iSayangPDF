// More PDF and picture operations: page tools, page numbers, watermark, signature, compress, text, picture converter.
import { AppError, parseRanges, stem } from "./util.js";
import { blobOf, closePdf, forPage, imageToCanvas, loadPdf, openPdf, pageGeometry, safeScale } from "./pdftools.js";

const { PDFDocument, StandardFonts, degrees, rgb } = PDFLib;

const pdfBlob = (bytes) => new Blob([bytes], { type: "application/pdf" });
const open = async (file) => loadPdf(await file.arrayBuffer(), file.name);

/** The page numbers (0 based) named by the text, or every page when the text is empty. */
function pickPages(text, total, emptyMeansAll = true) {
  if (!text?.trim() && emptyMeansAll) return Array.from({ length: total }, (_, i) => i);
  return [...new Set(parseRanges(text ?? "", total).flat())];
}

// ---------- page tools ----------
export async function removePages(file, { pages }) {
  const doc = await open(file);
  const drop = pickPages(pages, doc.getPageCount(), false);
  if (drop.length >= doc.getPageCount()) throw new AppError(`${file.name}: you cannot remove every page`);
  for (const index of drop.sort((a, b) => b - a)) doc.removePage(index);
  return { path: `${stem(file.name)}_removed.pdf`, blob: pdfBlob(await doc.save()) };
}

export async function extractPages(file, { pages }) {
  const source = await open(file);
  const keep = pickPages(pages, source.getPageCount(), false);
  const out = await PDFDocument.create();
  for (const page of await out.copyPages(source, keep)) out.addPage(page);
  return { path: `${stem(file.name)}_extract.pdf`, blob: pdfBlob(await out.save()) };
}

export async function rotatePages(file, { angle, pages }) {
  const doc = await open(file);
  for (const index of pickPages(pages, doc.getPageCount())) {
    const page = doc.getPage(index);
    page.setRotation(degrees((page.getRotation().angle + Number(angle)) % 360));
  }
  return { path: `${stem(file.name)}_rotated.pdf`, blob: pdfBlob(await doc.save()) };
}

// ---------- text drawn on pages ----------
const COLORS = {
  grey: rgb(0.45, 0.45, 0.45), black: rgb(0.1, 0.1, 0.1), red: rgb(0.8, 0.15, 0.15), blue: rgb(0.15, 0.3, 0.8),
};

function textWidth(font, text, size) {
  try {
    return font.widthOfTextAtSize(text, size);
  } catch {
    throw new AppError("Only letters, numbers and common symbols can be used in the text (no Chinese, Arabic, emoji…)");
  }
}

const MARGIN = 28;      // points from the edge of the page

/** "bottom-right" -> where to put something of this size, as a visible top-left position. */
function place(position, vw, vh, width, height) {
  const [row, column] = position.split("-");
  const x = column === "left" ? MARGIN : column === "right" ? vw - MARGIN - width : (vw - width) / 2;
  const y = row === "top" ? MARGIN : row === "bottom" ? vh - MARGIN - height : (vh - height) / 2;
  return [x, y];
}

export async function addPageNumbers(file, { position, format, start, skipFirst, size }) {
  const doc = await open(file);
  const font = await doc.embedFont(StandardFonts.Helvetica);
  const pages = doc.getPages();
  const first = skipFirst ? 1 : 0;
  const last = Number(start) + pages.length - first - 1;
  pages.forEach((page, index) => {
    if (index < first) return;
    const n = Number(start) + index - first;
    const text = { n: `${n}`, page: `Page ${n}`, of: `Page ${n} of ${last}`, slash: `${n} / ${last}` }[format];
    const { turn, vw, vh, point } = pageGeometry(page);
    const [x, top] = place(position, vw, vh, textWidth(font, text, size), size);
    const [px, py] = point(x, top + size * 0.8);          // the baseline sits a little below the top of the letters
    page.drawText(text, { x: px, y: py, size, font, color: COLORS.black, rotate: degrees(turn) });
  });
  return { path: `${stem(file.name)}_numbered.pdf`, blob: pdfBlob(await doc.save()) };
}

export async function addWatermark(file, { text, size, opacity, color, angle }) {
  if (!text.trim()) throw new AppError("Type the watermark text first");
  const doc = await open(file);
  const font = await doc.embedFont(StandardFonts.HelveticaBold);
  const width = textWidth(font, text, size);
  const ccw = (Number(angle) * Math.PI) / 180;
  for (const page of doc.getPages()) {
    const { turn, vw, vh, point } = pageGeometry(page);
    // Start of the baseline so that the text is centred on the page, whatever its angle.
    const along = [Math.cos(ccw), -Math.sin(ccw)], up = [-Math.sin(ccw), -Math.cos(ccw)], cap = size * 0.35;
    const x = vw / 2 - (width / 2) * along[0] - cap * up[0];
    const y = vh / 2 - (width / 2) * along[1] - cap * up[1];
    const [px, py] = point(x, y);
    page.drawText(text, { x: px, y: py, size, font, color: COLORS[color], opacity: Number(opacity), rotate: degrees(turn + Number(angle)) });
  }
  return { path: `${stem(file.name)}_watermarked.pdf`, blob: pdfBlob(await doc.save()) };
}

/**
 * Put the signature picture on the pages the user chose. `stamps` maps a page number (from 0) to
 * {x, y, w}: the top-left corner and the width, as fractions of the visible page, so the place is the
 * same wherever it was chosen (preview) and whatever size or turn the page has.
 */
export async function signPdf(file, { signature, stamps }) {
  if (!signature) throw new AppError("Add your signature first");
  const entries = [...(stamps ?? new Map())];
  if (!entries.length) throw new AppError(`${file.name}: click the page in the preview where the signature should go`);
  const doc = await open(file);
  const image = await doc.embedPng(await (await fetch(signature)).arrayBuffer());
  const pages = doc.getPages();
  for (const [number, stamp] of entries) {
    const page = pages[number];
    if (!page) continue;
    const { turn, vw, vh, point } = pageGeometry(page);
    const width = vw * Math.min(1, Math.max(0.02, stamp.w)), height = (width * image.height) / image.width;
    const left = Math.min(Math.max(0, stamp.x * vw), Math.max(0, vw - width));
    const top = Math.min(Math.max(0, stamp.y * vh), Math.max(0, vh - height));
    const [px, py] = point(left, top + height);               // the picture is anchored at its visible bottom-left corner
    page.drawImage(image, { x: px, y: py, width, height, rotate: degrees(turn) });
  }
  return { path: `${stem(file.name)}_signed.pdf`, blob: pdfBlob(await doc.save()) };
}

// ---------- pdf.js based ----------
const LEVELS = { strong: [72, 0.5], balanced: [110, 0.65], light: [150, 0.8] };

/** Smaller file: every page is redrawn as a picture, so the text can no longer be selected. */
export async function compressPdf(file, { level }, ctx) {
  const [dpi, quality] = LEVELS[level];
  const doc = await openPdf(await file.arrayBuffer(), file.name);
  const out = await PDFDocument.create();
  try {
    for (let i = 0; i < doc.numPages; i++) {
      if (ctx.cancelled) return null;
      ctx.progress(i, doc.numPages, `${file.name}: page ${i + 1} of ${doc.numPages}`);
      const page = await doc.getPage(i + 1);
      const size = page.getViewport({ scale: 1 });
      const canvas = document.createElement("canvas");
      const scale = safeScale(page, dpi);
      const viewport = page.getViewport({ scale });
      canvas.width = Math.max(1, Math.floor(viewport.width));
      canvas.height = Math.max(1, Math.floor(viewport.height));
      const context = canvas.getContext("2d");
      context.fillStyle = "#fff";
      context.fillRect(0, 0, canvas.width, canvas.height);
      await page.render({ canvasContext: context, viewport, canvas }).promise;
      page.cleanup();
      const jpeg = await out.embedJpg(new Uint8Array(await (await blobOf(canvas, "image/jpeg", quality)).arrayBuffer()));
      out.addPage([size.width, size.height]).drawImage(jpeg, { x: 0, y: 0, width: size.width, height: size.height });
      canvas.width = canvas.height = 0;
    }
  } finally {
    closePdf(doc);
  }
  const bytes = await out.save();
  if (bytes.length >= file.size) {
    throw new AppError(`${file.name} is already small, so compressing it would not help`);
  }
  return { path: `${stem(file.name)}_compressed.pdf`, blob: pdfBlob(bytes), saved: 1 - bytes.length / file.size };
}

export async function pdfToText(file, ctx) {
  const doc = await openPdf(await file.arrayBuffer(), file.name);
  const lines = [];
  try {
    for (let i = 0; i < doc.numPages; i++) {
      if (ctx.cancelled) return null;
      ctx.progress(i, doc.numPages, `${file.name}: page ${i + 1} of ${doc.numPages}`);
      const page = await doc.getPage(i + 1);
      const content = await page.getTextContent();
      let text = "";
      for (const item of content.items) text += item.str + (item.hasEOL ? "\n" : "");
      lines.push(`--- Page ${i + 1} ---`, text.trim(), "");
      page.cleanup();
    }
  } finally {
    closePdf(doc);
  }
  if (!lines.some((line, i) => i % 3 === 1 && line)) {
    throw new AppError(`${file.name} has no text to copy. It may be a scan (pictures of pages)`);
  }
  return { path: `${stem(file.name)}.txt`, blob: new Blob([lines.join("\n")], { type: "text/plain;charset=utf-8" }) };
}

// ---------- pictures ----------
const IMAGE_TYPES = { PNG: ["image/png", ".png"], JPG: ["image/jpeg", ".jpg"], WEBP: ["image/webp", ".webp"] };

export async function convertImage(entry, { format, size, quality }) {
  const [type, suffix] = IMAGE_TYPES[format];
  const canvas = await imageToCanvas(entry.file, forPage(entry.adj, 0), Number(size) || 8000, format === "JPG" ? "#fff" : null);
  const blob = await blobOf(canvas, type, Number(quality));
  if (blob.type !== type) throw new AppError(`This browser cannot save ${format} pictures`);
  return { path: `${stem(entry.file.name)}${suffix}`, blob };
}
