// Small helpers shared by every module.

/** An error whose message is safe and useful to show to the user as it is. */
export class AppError extends Error {}

/** Build a DOM element. Text is always added as text, never as HTML. */
export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === false || value == null) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat()) if (child != null) node.append(child);
  return node;
}

const ICONS = {
  convert: "M6 3h8l5 5v13H6z M14 3v5h5",
  merge: "M3 6h7v12H3z M14 6h7v12h-7z",
  split: "M6 9a3 3 0 100-6 3 3 0 000 6z M6 21a3 3 0 100-6 3 3 0 000 6z M20 4L8.1 15.9 M14.5 14.5L20 20 M8.1 8.1L12 12",
  image: "M3 5h18v14H3z M3 16l5-5 4 4 3-3 6 6 M16 9.5h.01",
  slides: "M3 4h18v12H3z M8 21l4-5 4 5",
  desktop: "M3 4h18v12H3z M8 20h8 M12 16v4",
  info: "M12 21a9 9 0 100-18 9 9 0 000 18z M12 11v6 M12 7.5h.01",
  scissors: "M6 9a3 3 0 100-6 3 3 0 000 6z M6 21a3 3 0 100-6 3 3 0 000 6z M20 4L8.1 15.9 M14.5 14.5L20 20 M8.1 8.1L12 12",
  download: "M12 3v12 M7 11l5 5 5-5 M4 20h16",
  remove: "M4 7h16 M10 11v6 M14 11v6 M6 7l1 13h10l1-13 M9 7V4h6v3",
  extract: "M6 3h8l5 5v13H6z M14 3v5h5 M9 15h6 M13 12l3 3-3 3",
  rotate: "M20 11a8 8 0 10-2.3 5.7 M20 4v7h-7",
  compress: "M4 4l6 6 M10 5v5H5 M20 4l-6 6 M14 5v5h5 M4 20l6-6 M10 19v-5H5 M20 20l-6-6 M14 19v-5h5",
  crop: "M6 2v16h16 M2 6h16v16",
  numbers: "M5 9h14 M5 15h14 M10 4L8 20 M16 4l-2 16",
  watermark: "M12 3c3 4 6 7 6 10a6 6 0 11-12 0c0-3 3-6 6-10z",
  sign: "M14.5 6.5l3 3 M5 19l1-4 9-9 3 3-9 9z M13 20h7",
  text: "M4 6h16 M4 10h16 M4 14h10 M4 18h12",
  imgconvert: "M4 8h14 M14 4l4 4-4 4 M20 16H6 M10 12l-4 4 4 4",
  search: "M11 18a7 7 0 100-14 7 7 0 000 14z M21 21l-4.5-4.5",
  chevron: "M6 9l6 6 6-6",
  back: "M15 5l-7 7 7 7",
  check: "M5 12l5 5 9-10",
  shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z M9 12l2 2 4-4",
  bolt: "M13 3L5 14h6l-1 7 8-11h-6z",
  offline: "M3 12a14 14 0 0118 0 M6 15.5a9 9 0 0112 0 M9.5 19a4 4 0 015 0 M4 4l16 16",
  pen: "M14.5 6.5l3 3 M5 19l1-4 9-9 3 3-9 9z",
  upload: "M12 16V4 M7 8l5-5 5 5 M4 20h16",
  moon: "M20 14.5A8.5 8.5 0 119.5 4 7 7 0 0020 14.5z",
  sun: "M12 16a4 4 0 100-8 4 4 0 000 8z M12 2v2 M12 20v2 M4.9 4.9l1.4 1.4 M17.7 17.7l1.4 1.4 M2 12h2 M20 12h2 M4.9 19.1l1.4-1.4 M17.7 6.3l1.4-1.4",
};

export function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

export const stem = (name) => name.replace(/\.[^.]*$/, "");
export const extension = (name) => (/\.[^.]*$/.exec(name)?.[0] ?? "").toLowerCase();
export const baseName = (path) => path.split("/").pop();

export function sizeText(bytes) {
  return bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

/** Remove characters Windows does not allow in file names. */
export const safeName = (text) => text.replace(/[\\/:*?"<>|]/g, "").trim();

export function download(blob, name) {
  const link = el("a", { href: URL.createObjectURL(blob), download: name });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 60000);
}

/** Never let two results share a path: "a.pdf", "a (2).pdf", ... */
export function uniquePaths(results) {
  const seen = new Set();
  for (const item of results) {
    let path = item.path;
    const dot = path.lastIndexOf(".");
    const [head, tail] = dot > path.lastIndexOf("/") ? [path.slice(0, dot), path.slice(dot)] : [path, ""];
    for (let n = 2; seen.has(path.toLowerCase()); n++) path = `${head} (${n})${tail}`;
    seen.add(path.toLowerCase());
    item.path = path;
  }
  return results;
}

export function makeZip(results) {
  const zip = new JSZip();
  for (const item of results) zip.file(item.path, item.blob, { createFolders: false });
  return zip.generateAsync({ type: "blob", compression: "STORE" });
}

/** "1-3, 5, 8-" -> [[0,1,2],[4],[7..total-1]] (page numbers become zero based) */
export function parseRanges(text, total) {
  const groups = [];
  for (const part of text.replace(/\s/g, "").split(",")) {
    if (!part) continue;
    const match = /^(\d*)(-?)(\d*)$/.exec(part);
    if (!match) throw new AppError(`'${part}' is not a valid page range`);
    const [, start, dash, end] = match;
    const first = start ? Number(start) : 1;
    const last = end ? Number(end) : dash ? total : first;
    if (!(first >= 1 && first <= last && last <= total)) {
      throw new AppError(`'${part}' is outside pages 1-${total}`);
    }
    groups.push(Array.from({ length: last - first + 1 }, (_, i) => first - 1 + i));
  }
  if (!groups.length) throw new AppError("Enter at least one page or range, for example 1-3, 5");
  return groups;
}

export function releasesUrl() {
  const owner = /^([^.]+)\.github\.io$/.exec(location.hostname)?.[1];
  const repo = location.pathname.split("/")[1];
  return owner && repo ? `https://github.com/${owner}/${repo}/releases/latest` : null;
}
