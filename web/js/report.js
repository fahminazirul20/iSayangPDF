// Problem reports. Nothing is sent automatically: the user reads the text and emails it themselves.
import { APP_NAME, SUPPORT_EMAIL, VERSION } from "./version.js";
import { el } from "./util.js";

const MAIL_LIMIT = 1500;        // longer mailto links are cut off by some mail programs

/** Hide the names of the user's files. */
export function scrub(text, names = []) {
  for (const name of [...new Set(names)].sort((a, b) => b.length - a.length)) {
    const dot = name.lastIndexOf(".");
    text = text.split(name).join(`<file>${dot > 0 ? name.slice(dot) : ""}`);
    const stem = dot > 0 ? name.slice(0, dot) : name;
    if (stem.length > 3) text = text.split(stem).join("<file>");
  }
  return text.split(location.origin).join("<site>");
}

export function buildReport(details, names = []) {
  return [
    `${APP_NAME} (web) ${VERSION}`,
    `Time: ${new Date().toISOString().slice(0, 16).replace("T", " ")} UTC`,
    `Browser: ${navigator.userAgent}`,
    "",
    "What were you doing when this happened?",
    "",
    "",
    "Error details:",
    scrub(details, names).trim(),
  ].join("\n");
}

export function mailUrl(report) {
  const body = report.length > MAIL_LIMIT
    ? `${report.slice(0, MAIL_LIMIT)}\n\n[Cut short. The full report was copied: press Ctrl+V to paste it here.]`
    : report;
  return `mailto:${SUPPORT_EMAIL}?subject=${encodeURIComponent(`${APP_NAME} (web) ${VERSION} problem report`)}&body=${encodeURIComponent(body)}`;
}

let dialog, text, status, heading, getNames = () => [];

function build() {
  heading = el("h2", {});
  text = el("textarea", { rows: "14", spellcheck: "false", "aria-label": "Report text" });
  status = el("span", { class: "muted grow" });
  const copy = async () => {
    try { await navigator.clipboard.writeText(text.value); status.textContent = "Copied"; return true; }
    catch { text.select(); status.textContent = "Press Ctrl+C to copy"; return false; }
  };
  dialog = el("dialog", { class: "modal", "aria-label": "Report a problem" },
    heading,
    el("p", { class: "muted" },
      `You can send this to the developer (${SUPPORT_EMAIL}). Check the text first and remove anything private. `,
      "Nothing is sent until you press Send in your email."),
    text,
    el("div", { class: "toolbar" },
      status,
      el("button", { type: "button", onclick: copy }, "Copy"),
      el("button", { type: "button", onclick: () => dialog.close() }, "Close"),
      el("button", { type: "button", class: "primary", onclick: async () => {
        await copy();
        location.href = mailUrl(text.value);
        status.textContent = "Opening your email. The report is also copied.";
      } }, "Email report")));
  document.body.append(dialog);
}

export function showReport(message, details) {
  if (!dialog) build();
  if (dialog.open) return;
  heading.textContent = message;
  text.value = buildReport(details, getNames());
  status.textContent = "";
  dialog.showModal();
}

/** Catch unexpected errors. names() lists the user's file names, which reports must hide. */
export function installReporting(names) {
  getNames = names;
  addEventListener("error", (event) => {
    if (/ResizeObserver/.test(event.message)) return;
    showReport("Something went wrong.", `${event.message}\n${event.error?.stack ?? ""}`);
  });
  addEventListener("unhandledrejection", (event) => {
    const error = event.reason;
    showReport("Something went wrong.", `${error?.message ?? error}\n${error?.stack ?? ""}`);
  });
}
