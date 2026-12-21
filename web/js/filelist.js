// The file list: tick boxes, drag and drop, reordering.
import { el, extension, icon, sizeText } from "./util.js";

export const IMAGE_EXT = [".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".avif"];
export const PDF_EXT = [".pdf"];

let nextId = 1;

export class FileList {
  /** accept: allowed extensions. onSelect(entry|null) and onChange() are called when needed. */
  constructor({ accept, onSelect, onChange }) {
    this.accept = accept;
    this.onSelect = onSelect;
    this.onChange = onChange;
    this.entries = [];          // {id, file, kind, checked, adj}
    this.currentId = null;
    this.dragId = null;

    this.input = el("input", { type: "file", multiple: true, accept: accept.join(","), hidden: true });
    this.input.addEventListener("change", () => { this.add(this.input.files); this.input.value = ""; });
    this.folderInput = el("input", { type: "file", multiple: true, webkitdirectory: true, hidden: true });
    this.folderInput.addEventListener("change", () => { this.add(this.folderInput.files); this.folderInput.value = ""; });

    this.list = el("ul", { class: "files", tabindex: "0", "aria-label": "Files" });
    this.list.addEventListener("keydown", (event) => {
      if (event.key === "Delete") this.remove(this.currentId);
    });
    for (const type of ["dragenter", "dragover"]) {
      this.list.addEventListener(type, (event) => {
        if (!event.dataTransfer?.types.includes("Files")) return;
        event.preventDefault();
        this.list.classList.add("dropping");
      });
    }
    this.list.addEventListener("dragleave", (event) => {
      if (!this.list.contains(event.relatedTarget)) this.list.classList.remove("dropping");
    });
    this.list.addEventListener("drop", (event) => {
      this.list.classList.remove("dropping");
      if (!event.dataTransfer?.files.length) return;
      event.preventDefault();
      this.add(event.dataTransfer.files);
    });

    const button = (text, action, title) => el("button", { type: "button", title, onclick: action }, text);
    this.root = el("div", { class: "filelist" },
      el("div", { class: "toolbar" },
        button("＋ Add files", () => this.input.click()),
        button("Add folder", () => this.folderInput.click()),
        el("span", { class: "grow" }),
        button("↑\uFE0E", () => this.move(-1), "Move up"),
        button("↓\uFE0E", () => this.move(1), "Move down")),
      this.list,
      el("div", { class: "toolbar" },
        button("Select all", () => this.tick(true)),
        button("Select none", () => this.tick(false)),
        button("Remove", () => this.remove(this.currentId)),
        button("Clear", () => this.clear())),
      this.input, this.folderInput);
    this.render();
  }

  add(files) {
    const known = new Set(this.entries.map((e) => `${e.file.name}|${e.file.size}|${e.file.lastModified}`));
    let first = null;
    for (const file of [...files].sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }))) {
      const key = `${file.name}|${file.size}|${file.lastModified}`;
      if (!this.accept.includes(extension(file.name)) || known.has(key)) continue;
      known.add(key);
      const entry = { id: nextId++, file, kind: extension(file.name) === ".pdf" ? "pdf" : "image", checked: true, adj: null };
      this.entries.push(entry);
      first ??= entry;
    }
    if (first) this.select(first.id, false);
    this.render();
    this.onChange?.();
  }

  get current() { return this.entries.find((e) => e.id === this.currentId) ?? null; }
  get checked() { return this.entries.filter((e) => e.checked); }

  select(id, redraw = true) {
    this.currentId = id;
    if (redraw) this.render();
    this.onSelect?.(this.current);
  }

  tick(on) { this.entries.forEach((e) => (e.checked = on)); this.render(); this.onChange?.(); }

  remove(id) {
    const at = this.entries.findIndex((e) => e.id === id);
    if (at < 0) return;
    this.entries.splice(at, 1);
    const next = this.entries[Math.min(at, this.entries.length - 1)];
    this.currentId = next?.id ?? null;
    this.render();
    this.onChange?.();
    this.onSelect?.(this.current);
  }

  clear() {
    this.entries = [];
    this.currentId = null;
    this.render();
    this.onChange?.();
    this.onSelect?.(null);
  }

  move(step) { this.moveTo(this.currentId, this.entries.findIndex((e) => e.id === this.currentId) + step); }

  moveTo(id, target) {
    const at = this.entries.findIndex((e) => e.id === id);
    if (at < 0 || target < 0 || target >= this.entries.length) return;
    const [entry] = this.entries.splice(at, 1);
    this.entries.splice(target, 0, entry);
    this.render();
    this.onChange?.();
  }

  /** Update the "adjusted" tag after crop settings change. */
  refresh() { this.render(); }

  render() {
    this.list.replaceChildren();
    this.list.classList.toggle("empty", !this.entries.length);
    if (!this.entries.length) {
      this.list.append(el("li", { class: "placeholder" },
        icon("upload"),
        el("strong", {}, "Drop your files here"),
        el("span", { class: "muted" }, `${this.accept.map((e) => e.slice(1).toUpperCase()).join(", ")} files`),
        el("button", { type: "button", class: "primary", onclick: () => this.input.click() }, "Choose files")));
      return;
    }
    for (const entry of this.entries) {
      const row = el("li", {
        class: `file${entry.id === this.currentId ? " current" : ""}`, draggable: "true",
        "aria-selected": String(entry.id === this.currentId),
      });
      const box = el("input", { type: "checkbox", "aria-label": `Include ${entry.file.name}` });
      box.checked = entry.checked;
      box.addEventListener("click", (event) => event.stopPropagation());
      box.addEventListener("change", () => { entry.checked = box.checked; this.onChange?.(); });
      const name = el("span", { class: "name", title: entry.file.name }, entry.file.name);
      row.append(...[
        box,
        el("span", { class: `badge ${entry.kind}` }, entry.kind === "pdf" ? "PDF" : "IMG"),
        name,
        entry.adj ? el("span", { class: "tag" }, icon("scissors"), "adjusted") : null,
        el("span", { class: "size muted" }, sizeText(entry.file.size)),
        el("button", { type: "button", class: "x", title: "Remove", "aria-label": `Remove ${entry.file.name}`,
          onclick: (event) => { event.stopPropagation(); this.remove(entry.id); } }, "✕"),
      ].filter(Boolean));
      row.addEventListener("click", () => this.select(entry.id));
      row.addEventListener("dragstart", (event) => {
        this.dragId = entry.id;
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", entry.file.name);
      });
      row.addEventListener("dragend", () => { this.dragId = null; this.list.querySelectorAll(".over").forEach((n) => n.classList.remove("over")); });
      row.addEventListener("dragover", (event) => {
        if (this.dragId == null) return;       // not our own item: a file being dropped
        event.preventDefault();
        event.stopPropagation();
        row.classList.add("over");
      });
      row.addEventListener("dragleave", () => row.classList.remove("over"));
      row.addEventListener("drop", (event) => {
        if (this.dragId == null) return;
        event.preventDefault();
        event.stopPropagation();
        this.moveTo(this.dragId, this.entries.findIndex((e) => e.id === entry.id));
      });
      this.list.append(row);
    }
  }
}
