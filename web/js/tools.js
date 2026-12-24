// What each tool does. app.js turns these descriptions into cards and pages.
import { IMAGE_EXT, PDF_EXT } from "./filelist.js";
import { buildPdf, pdfToImages, pdfToPptx, splitPdf } from "./pdftools.js";
import {
  addPageNumbers, addWatermark, compressPdf, convertImage, extractPages, pdfToText, removePages, rotatePages, signPdf,
} from "./pdfedit.js";
import { safeName, stem } from "./util.js";

const pdfBlob = (bytes) => new Blob([bytes], { type: "application/pdf" });

export const GROUPS = [
  ["organize", "Organize"], ["optimize", "Optimize"], ["convert", "Convert"], ["edit", "Edit"],
];

const POSITIONS = [
  ["bottom-center", "Bottom centre"], ["bottom-right", "Bottom right"], ["bottom-left", "Bottom left"],
  ["top-center", "Top centre"], ["top-right", "Top right"], ["top-left", "Top left"],
];

/** Run a function on every ticked PDF and give back its result files. */
const perFile = (work, zipName) => async (entries, o, ctx) => ({
  results: await ctx.each(entries, (entry) => work(entry.file, o, ctx)),
  zipName: entries.length === 1 ? `${stem(entries[0].file.name)}.zip` : zipName,
});

export const TOOLS = [
  // ----- organize -----
  {
    id: "merge", group: "organize", icon: "merge", nav: "Merge PDF", title: "Merge PDF",
    desc: "Join PDF files and pictures into one PDF, in the order you want.",
    subtitle: "Join PDF files and images into one PDF. Drag files or use ↑ ↓ to set the order.",
    accept: [...PDF_EXT, ...IMAGE_EXT], adjust: true, action: "Merge into one PDF",
    options: [{ id: "name", type: "text", label: "File name", value: "merged" }],
    async run(entries, o, ctx) {
      const bytes = await buildPdf(entries, ctx);
      const name = safeName(o.name).replace(/\.pdf$/i, "") || "merged";
      return { results: bytes ? [{ path: `${name}.pdf`, blob: pdfBlob(bytes) }] : [] };
    },
  },
  {
    id: "split", group: "organize", icon: "split", nav: "Split PDF", title: "Split PDF",
    desc: "Cut one PDF into separate files: every page, every N pages, or the pages you pick.",
    subtitle: "Each ticked PDF is split into separate files. Several files are downloaded together as a zip.",
    accept: PDF_EXT, action: "Split PDF",
    options: [
      { id: "mode", type: "select", label: "Split by", choices: [["every", "Every page as a separate file"], ["chunk", "Every N pages"], ["ranges", "Page ranges"]] },
      { id: "size", type: "number", label: "Pages per file", value: 2, min: 1, showIf: (o) => o.mode === "chunk" },
      { id: "ranges", type: "text", label: "Ranges", placeholder: "Example: 1-3, 5, 8-", showIf: (o) => o.mode === "ranges" },
      { id: "single", type: "checkbox", label: "Put all ranges together in one file", showIf: (o) => o.mode === "ranges" },
    ],
    async run(entries, o, ctx) {
      const results = await ctx.each(entries, (entry) => splitPdf(entry.file, o));
      return { results, zipName: entries.length === 1 ? `${stem(entries[0].file.name)}_split.zip` : "split-pdfs.zip" };
    },
  },
  {
    id: "remove", group: "organize", icon: "remove", nav: "Remove pages", title: "Remove pages",
    desc: "Delete the pages you do not need from a PDF.",
    subtitle: "Type the pages to delete. The rest stay in the same order.",
    accept: PDF_EXT, action: "Remove pages",
    options: [{ id: "pages", type: "text", label: "Pages to remove", placeholder: "Example: 2, 4-6", hint: "Use commas and dashes. 8- means page 8 to the end." }],
    run: perFile(async (file, o) => removePages(file, o), "pages-removed.zip"),
  },
  {
    id: "extract", group: "organize", icon: "extract", nav: "Extract pages", title: "Extract pages",
    desc: "Keep only the pages you choose and save them as a new PDF.",
    subtitle: "Type the pages to keep. They are saved in the order you type them.",
    accept: PDF_EXT, action: "Extract pages",
    options: [{ id: "pages", type: "text", label: "Pages to keep", placeholder: "Example: 1-3, 7", hint: "Use commas and dashes. 8- means page 8 to the end." }],
    run: perFile(async (file, o) => extractPages(file, o), "extracted.zip"),
  },
  {
    id: "rotate", group: "organize", icon: "rotate", nav: "Rotate PDF", title: "Rotate PDF",
    desc: "Turn every page, or only some pages, to the right way up.",
    subtitle: "Choose how far to turn the pages. Leave the page box empty to turn all of them.",
    accept: PDF_EXT, action: "Rotate PDF",
    options: [
      { id: "angle", type: "select", label: "Turn", choices: [["90", "Right 90°"], ["270", "Left 90°"], ["180", "Upside down 180°"]] },
      { id: "pages", type: "text", label: "Only pages", placeholder: "All pages", hint: "Example: 2-4, 7" },
    ],
    run: perFile(async (file, o) => rotatePages(file, o), "rotated.zip"),
  },

  // ----- optimize -----
  {
    id: "compress", group: "optimize", icon: "compress", nav: "Compress PDF", title: "Compress PDF",
    desc: "Make a PDF smaller so it is easy to email or upload.",
    subtitle: "Every page is saved as a picture to make the file smaller. The text can no longer be selected or searched.",
    accept: PDF_EXT, action: "Compress PDF",
    options: [{ id: "level", type: "select", label: "Compression", value: "balanced",
      choices: [["strong", "Smallest file (low quality)"], ["balanced", "Balanced"], ["light", "Best quality (larger file)"]] }],
    async run(entries, o, ctx) {
      const results = await ctx.each(entries, (entry) => compressPdf(entry.file, o, ctx));
      return { results, zipName: "compressed.zip", note: results.length ? `Saved ${Math.round((results.reduce((sum, r) => sum + r.saved, 0) / results.length) * 100)}% on average` : "" };
    },
  },

  // ----- convert -----
  {
    id: "convert", group: "convert", icon: "convert", nav: "Images to PDF", title: "Images to PDF",
    desc: "Turn JPG, PNG and other pictures into PDF files, or combine them into one.",
    subtitle: "Turn pictures into PDF files. Tick the ones you want to convert. Word, PowerPoint and Excel files need the Windows app.",
    accept: IMAGE_EXT, adjust: true, action: "Convert to PDF",
    options: [{ id: "combine", type: "checkbox", label: "Combine all selected images into one PDF (in list order)" }],
    async run(entries, o, ctx) {
      if (o.combine && entries.length > 1) {
        const bytes = await buildPdf(entries, ctx);
        return bytes ? { results: [{ path: `${stem(entries[0].file.name)}_combined.pdf`, blob: pdfBlob(bytes) }] } : { results: [] };
      }
      const results = await ctx.each(entries, async (entry) => {
        const bytes = await buildPdf([entry], ctx, false);
        return bytes && { path: `${stem(entry.file.name)}.pdf`, blob: pdfBlob(bytes) };
      });
      return { results, zipName: "converted-pdfs.zip" };
    },
  },
  {
    id: "images", group: "convert", icon: "image", nav: "PDF to Images", title: "PDF to Images",
    desc: "Save every page of a PDF as a PNG, JPG or WEBP picture.",
    subtitle: "Every page becomes an image. The images are downloaded together as a zip.",
    accept: PDF_EXT, action: "Export images",
    options: [
      { id: "format", type: "select", label: "Image type", choices: [["PNG", "PNG"], ["JPG", "JPG"], ["WEBP", "WEBP"]] },
      { id: "dpi", type: "select", label: "Quality", value: "150", choices: [["96", "Screen (96 DPI)"], ["150", "Good (150 DPI)"], ["300", "Print (300 DPI)"]] },
    ],
    async run(entries, o, ctx) {
      const results = await ctx.each(entries, (entry) => pdfToImages(entry.file, { format: o.format, dpi: Number(o.dpi) }, ctx));
      return { results, zipName: entries.length === 1 ? `${stem(entries[0].file.name)}_images.zip` : "pdf-images.zip", always: true };
    },
  },
  {
    id: "pptx", group: "convert", icon: "slides", nav: "PDF to PowerPoint", title: "PDF to PowerPoint",
    desc: "Turn each PDF page into a PowerPoint slide (as a picture).",
    subtitle: "Each PDF page becomes a picture slide. It looks like the PDF, but the text cannot be edited.",
    accept: PDF_EXT, action: "Convert to PowerPoint", options: [],
    async run(entries, o, ctx) {
      const results = await ctx.each(entries, async (entry) => {
        const blob = await pdfToPptx(entry.file, ctx);
        return blob && { path: `${stem(entry.file.name)}.pptx`, blob };
      });
      return { results, zipName: "presentations.zip" };
    },
  },
  {
    id: "text", group: "convert", icon: "text", nav: "PDF to Text", title: "PDF to Text",
    desc: "Copy all the text out of a PDF into a plain .txt file.",
    subtitle: "Works for PDFs made on a computer. A scanned PDF is only pictures and has no text to copy.",
    accept: PDF_EXT, action: "Extract text", options: [],
    run: perFile(async (file, o, ctx) => pdfToText(file, ctx), "texts.zip"),
  },
  {
    id: "imgconvert", group: "convert", icon: "imgconvert", nav: "Convert images", title: "Convert images",
    desc: "Change pictures to PNG, JPG or WEBP, make them smaller, and crop or rotate them.",
    subtitle: "Change the type of your pictures, shrink them, or crop and rotate them first.",
    accept: IMAGE_EXT, adjust: true, action: "Convert images",
    options: [
      { id: "format", type: "select", label: "Save as", value: "JPG", choices: [["JPG", "JPG"], ["PNG", "PNG"], ["WEBP", "WEBP"]] },
      { id: "size", type: "select", label: "Largest side", value: "0",
        choices: [["0", "Keep original size"], ["3840", "3840 px (4K)"], ["1920", "1920 px (Full HD)"], ["1280", "1280 px"], ["800", "800 px"]] },
      { id: "quality", type: "select", label: "Quality", value: "0.85", showIf: (o) => o.format !== "PNG",
        choices: [["0.95", "Best"], ["0.85", "Good"], ["0.7", "Smaller file"], ["0.5", "Smallest file"]] },
    ],
    async run(entries, o, ctx) {
      const results = await ctx.each(entries, (entry) => convertImage(entry, o));
      return { results, zipName: "converted-images.zip" };
    },
  },

  // ----- edit -----
  {
    id: "crop", group: "edit", icon: "crop", nav: "Crop PDF", title: "Crop PDF",
    desc: "Cut away margins or unwanted parts of pages, and rotate pages.",
    subtitle: "Pick a file, press Adjust / Crop, then save. Cropping only hides the cut area: it is still inside the file.",
    accept: PDF_EXT, adjust: true, action: "Save cropped PDF", options: [],
    async run(entries, o, ctx) {
      const results = await ctx.each(entries, async (entry) => ({
        path: `${stem(entry.file.name)}_cropped.pdf`, blob: pdfBlob(await buildPdf([entry], ctx, false)),
      }));
      return { results, zipName: "cropped-pdfs.zip" };
    },
  },
  {
    id: "numbers", group: "edit", icon: "numbers", nav: "Page numbers", title: "Page numbers",
    desc: "Add page numbers to a PDF. Choose where and how they look.",
    subtitle: "Numbers are printed on every page of each ticked PDF.",
    accept: PDF_EXT, action: "Add page numbers",
    options: [
      { id: "position", type: "select", label: "Position", choices: POSITIONS },
      { id: "format", type: "select", label: "Look", choices: [["n", "1"], ["page", "Page 1"], ["of", "Page 1 of 10"], ["slash", "1 / 10"]] },
      { id: "start", type: "number", label: "Start at", value: 1, min: 0 },
      { id: "size", type: "number", label: "Text size", value: 11, min: 6 },
      { id: "skipFirst", type: "checkbox", label: "Do not number the first page (cover)" },
    ],
    run: perFile(async (file, o) => addPageNumbers(file, o), "numbered.zip"),
  },
  {
    id: "watermark", group: "edit", icon: "watermark", nav: "Watermark", title: "Watermark",
    desc: "Stamp text such as CONFIDENTIAL or DRAFT across every page.",
    subtitle: "The text is placed in the middle of every page of each ticked PDF.",
    accept: PDF_EXT, action: "Add watermark",
    options: [
      { id: "text", type: "text", label: "Watermark text", value: "CONFIDENTIAL" },
      { id: "size", type: "number", label: "Text size", value: 64, min: 8 },
      { id: "angle", type: "select", label: "Direction", value: "45", choices: [["45", "Diagonal"], ["0", "Straight"]] },
      { id: "color", type: "select", label: "Colour", choices: [["grey", "Grey"], ["red", "Red"], ["blue", "Blue"], ["black", "Black"]] },
      { id: "opacity", type: "select", label: "Strength", value: "0.3", choices: [["0.15", "Light"], ["0.3", "Medium"], ["0.55", "Strong"]] },
    ],
    run: perFile(async (file, o) => addWatermark(file, o), "watermarked.zip"),
  },
  {
    id: "sign", group: "edit", icon: "sign", nav: "Sign PDF", title: "Sign PDF",
    desc: "Draw or upload your signature and place it anywhere on any page.",
    subtitle: "Add your signature (draw it or upload a picture), then click the page in the preview where it should go. Drag to move it, drag the corner to resize. This is a picture of your signature, not a certified digital signature.",
    accept: PDF_EXT, action: "Sign PDF", place: true,
    options: [{ id: "signature", type: "signature", label: "Signature" }],
    /** What is still missing before the button works, or "" when all is ready. */
    needs(entries) {
      const unsigned = entries.find((entry) => !entry.stamps?.size);
      return unsigned ? `Click the page in the preview to place your signature${entries.length > 1 ? ` (${unsigned.file.name})` : ""}` : "";
    },
    async run(entries, o, ctx) {
      return {
        results: await ctx.each(entries, (entry) => signPdf(entry.file, { signature: o.signature, stamps: entry.stamps })),
        zipName: entries.length === 1 ? `${stem(entries[0].file.name)}.zip` : "signed.zip",
      };
    },
  },
];

export const toolById = (id) => TOOLS.find((tool) => tool.id === id);
