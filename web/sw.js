// Lets the site open without internet after the first visit.
// Network first, so a new version always wins when you are online. Only this site's own files are kept.
const CACHE = "isayangpdf-v1";
const CORE = [
  "./", "index.html", "css/app.css", "favicon.svg", "logo.svg", "manifest.webmanifest",
  "js/app.js", "js/crop.js", "js/filelist.js", "js/pdfedit.js", "js/pdftools.js", "js/preview.js", "js/report.js",
  "js/signature.js", "js/tools.js", "js/util.js", "js/version.js",
  "vendor/pdf-lib.min.js", "vendor/jszip.min.js", "vendor/pptxgen.bundle.js", "vendor/pdf.min.mjs", "vendor/pdf.worker.min.mjs",
];

self.addEventListener("install", (event) => {
  self.skipWaiting();
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(CORE)).catch(() => {}));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
      .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET" || new URL(request.url).origin !== location.origin) return;
  event.respondWith(
    fetch(request)
      .then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(request, copy));
        }
        return response;
      })
      .catch(() => caches.match(request, { ignoreSearch: true }).then((hit) => hit ?? Response.error())));
});
