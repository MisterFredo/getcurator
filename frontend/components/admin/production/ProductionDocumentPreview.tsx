"use client";

import { useMemo, useRef, useState } from "react";
import type { DocumentChart, DocumentPage, ProductionDocument } from "@/types/production-document";
import { productionPdfFilename } from "@/lib/production-export";
import type { PdfExportContext } from "@/lib/production-export";

const escape = (value: string) => value.replace(/[&<>"']/g, c => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[c] || c));
const number = (value: number) => value.toLocaleString("fr-FR", { maximumSignificantDigits: 6 });

export type ProductionSourceMetadata = Record<string, {
  title?: string | null; source_name?: string | null;
  original_title?: string | null; url?: string | null; published_at?: string | null; publication_day?: string | null;
}>;
function safeUrl(value?: string | null): string | null {
  try {
    if (!value) return null;
    const parsed = new URL(value);
    return ["https:", "http:"].includes(parsed.protocol) ? parsed.href : null;
  } catch { return null; }
}

function chartHtml(chart: DocumentChart): string {
  const points = chart.points;
  const values = points.map(p => p.value);
  const low = Math.min(0, ...values);
  const high = Math.max(0, ...values);
  const span = high - low || 1;
  let drawing = "";
  if (chart.kind === "COMPARISON") {
    const x = (value: number) => 300 + (value - low) / span * 350;
    const zero = x(0);
    drawing = `<line x1="${zero}" y1="0" x2="${zero}" y2="${points.length * 35}" stroke="#a9bcc4"/>`;
    points.forEach((point, index) => {
      const y = index * 35 + 5;
      const end = x(point.value);
      drawing += `<text x="2" y="${y + 17}" font-size="12" fill="#142333">${escape(point.label)}</text><rect x="${Math.min(zero, end)}" y="${y}" width="${Math.abs(end - zero)}" height="24" rx="2" fill="${point.value >= 0 ? "#008c80" : "#718592"}"/><text x="${point.value < 0 ? end - 7 : end + 7}" y="${y + 17}" text-anchor="${point.value < 0 ? "end" : "start"}" font-size="12" fill="#142333">${escape(number(point.value))}</text>`;
    });
    drawing += `<text x="${zero}" y="${points.length * 35 + 14}" text-anchor="middle" font-size="10" fill="#60727e">0</text>`;
  } else {
    const bottom = 128;
    const x = (index: number) => 65 + index / (points.length - 1) * 600;
    const y = (value: number) => bottom - (value - low) / span * 90;
    drawing = `<line x1="65" y1="${bottom}" x2="665" y2="${bottom}" stroke="#a9bcc4"/><polyline fill="none" stroke="#008c80" stroke-width="3" points="${points.map((p, i) => `${x(i)},${y(p.value)}`).join(" ")}"/>`;
    points.forEach((point, index) => {
      drawing += `<circle cx="${x(index)}" cy="${y(point.value)}" r="4" fill="#008c80"/><text x="${x(index)}" y="${y(point.value) - 10}" text-anchor="middle" font-size="12">${escape(number(point.value))}</text><text x="${x(index)}" y="150" text-anchor="middle" font-size="11">${escape(point.label)}</text>`;
    });
  }
  const height = chart.kind === "COMPARISON" ? points.length * 35 + 25 : 165;
  return `<div class="chart"><h3>${escape(chart.title)}</h3><p class="context">${escape(chart.measure)} · ${escape(chart.unit)} · ${escape(chart.scope)}</p><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 ${height}" style="height:${Math.min(190, height)}px" role="img" aria-label="${escape(chart.title)}">${drawing}</svg><p class="chart-note">${escape(chart.comparability_note)} · ${escape(Array.from(new Set(points.map(p => p.source_id))).join(", "))}</p></div>`;
}

const STYLES = `
:root{--ink:#142333;--teal:#008c80;--muted:#60727e;--line:#dfe8eb}*{box-sizing:border-box}html,body{margin:0;background:#e8edef;color:var(--ink);font-family:Arial,Helvetica,sans-serif}
.sheet{width:297mm;min-height:210mm;padding:12mm 17mm;margin:20px auto;background:#fbfcfc;box-shadow:0 8px 30px #14233314}
.header{display:flex;justify-content:space-between;align-items:center;padding-bottom:5mm;border-bottom:1px solid var(--line)}.brand{font-size:19px;font-weight:700}.brand span{color:var(--teal);margin-right:8px}.tagline{font-size:10px;color:var(--muted)}
.eyebrow{margin-top:6mm;color:var(--teal);font-size:10px;letter-spacing:1px;text-transform:uppercase;font-weight:700}h1{font-size:31px;line-height:1.14;letter-spacing:-.7px;margin:4mm 0 6mm}h3{font-size:12px;margin:0 0 2mm}
p,li{font-size:13px;line-height:1.55}p{margin:0 0 3mm}ul{padding-left:5mm;margin:0 0 4mm}li{margin-bottom:2mm}.bullets{display:grid;grid-template-columns:1fr 1fr;gap:4mm;list-style:none;padding:0}.bullets li{padding:4mm;background:#eef6f4;border-top:2px solid var(--teal)}
.metrics{display:flex;gap:4mm;margin-bottom:5mm;break-inside:avoid}.metric{flex:1;min-width:0;background:#eef6f4;padding:3mm;border-top:2px solid var(--teal)}.value{overflow-wrap:anywhere;font-size:29px;font-weight:700;color:var(--teal);line-height:1.15;margin-bottom:2mm}.label{overflow-wrap:anywhere;font-size:12px;line-height:1.4}.context{overflow-wrap:anywhere;font-size:10px;color:var(--muted);line-height:1.4;margin-top:2mm}.chart{margin-bottom:4mm;break-inside:avoid}.chart svg{display:block;width:100%;margin:2mm 0}.chart-note{font-size:9px;color:var(--muted)}
.takeaway{color:#142333;background:#eaf5f2;border-left:3px solid var(--teal);padding:3mm 4mm;break-inside:avoid}.notes{font-size:10px;color:var(--muted);line-height:1.4;margin-bottom:2mm}.footer{display:flex;justify-content:space-between;border-top:1px solid var(--line);padding-top:3mm;margin-top:5mm;font-size:9px;color:var(--muted)}
.cover{background:#fbfcfc;color:var(--ink);display:flex;flex-direction:column;border-top:3mm solid var(--teal);padding-top:9mm}
.cover .header{border-color:var(--line);padding-bottom:5mm}.cover .tagline{color:var(--muted)}
.cover .eyebrow{margin-top:13mm;color:var(--teal);letter-spacing:1.6px;font-size:10px}
.cover h1{font-size:46px;line-height:1.08;letter-spacing:-1.5px;margin:5mm 0 4mm;max-width:245mm;overflow-wrap:anywhere;color:var(--ink)}
.cover .cover-period{display:block;margin-top:3mm;color:var(--teal);font-size:23px;font-weight:400;letter-spacing:-.3px;line-height:1.2}
.cover .subtitle{font-size:19px;line-height:1.4;color:#435c69;max-width:220mm;margin-bottom:7mm}
.cover .cover-introduction{display:grid;grid-template-columns:1fr 1fr;gap:7mm;padding:5mm 6mm;margin-bottom:5mm;background:#f0f5f5;border-left:2px solid var(--teal);break-inside:avoid}
.cover .cover-introduction p{font-size:12px;line-height:1.55;margin:0}.cover .cover-introduction p:only-child{grid-column:1/-1;max-width:220mm}
.cover .takeaway{font-size:13px;line-height:1.45;background:#eaf5f2;color:var(--ink);margin-bottom:4mm;padding:3mm 4mm}
.cover .notes{font-size:9px;line-height:1.4;color:var(--muted)}.cover .footer{margin-top:auto;padding-top:3mm;border-color:var(--line);color:var(--muted)}
.cover.compact .eyebrow{margin-top:8mm}.cover.compact h1{font-size:38px;margin:4mm 0}.cover.compact .subtitle{margin-bottom:4mm;font-size:17px}.cover.compact .cover-introduction{padding:4mm 5mm;gap:5mm;margin-bottom:4mm}

.has-visual p,.has-visual li{font-size:12px}.has-visual .notes,.has-visual .context{font-size:9px}.has-visual .value{font-size:28px}.has-visual .chart-note{font-size:9px}
.bibliography{columns:2;column-gap:8mm;list-style:none;padding:0}.bibliography li{font-size:10px;line-height:1.4;break-inside:avoid;margin-bottom:3mm}.source-label{font-weight:700}.source-report{color:var(--muted)}
.sources-page .bibliography{columns:3;column-gap:6mm}.sources-page .bibliography li{margin-bottom:2mm}.sources-page p,.sources-page li{font-size:11px;line-height:1.4}.sources-page h1{margin-bottom:4mm}
.compact{padding:9mm 15mm}.compact .header{padding-bottom:3mm}.compact .eyebrow{margin-top:4mm}.compact h1{font-size:28px;margin:3mm 0 4mm}.compact p{margin-bottom:2mm}.compact .footer{margin-top:3mm;padding-top:2mm}.compact .chart svg{max-height:110px}.compact .metrics{margin-bottom:2mm}.compact .notes{margin-bottom:1mm}.compact .takeaway{padding:2mm 3mm}
.compact.summary-page .bullets{gap:3mm;margin-bottom:3mm}.compact.summary-page .bullets li{padding:2mm 3mm;margin-bottom:0}.compact.summary-page .metric{padding:2mm 3mm}.compact.summary-page .value{font-size:24px}.compact.summary-page .takeaway{margin-bottom:2mm}.compact.summary-page .notes{font-size:9px}.footer{break-inside:avoid;page-break-inside:avoid}
.monthly-report .sheet:not(.cover):not(.sources-page):not(.summary-page):not(.compact) p,.monthly-report .sheet:not(.cover):not(.sources-page):not(.summary-page):not(.compact) li{font-size:14px;line-height:1.5}
.monthly-report .sheet .notes{font-size:10px!important;line-height:1.4}.monthly-report .sheet .complement-label{font-size:10px!important}
.monthly-report .cover h1{font-size:52px;max-width:235mm;margin-top:7mm;margin-bottom:6mm}
.monthly-report .cover .eyebrow{margin-top:18mm}.monthly-report .cover .subtitle{font-size:20px;max-width:225mm;margin-bottom:9mm}
.monthly-report .cover .cover-introduction{padding:7mm;max-width:225mm}.monthly-report .cover .cover-introduction p{font-size:14px;line-height:1.6}
.monthly-report .cover .takeaway{font-size:15px;padding:4mm 6mm;max-width:225mm}
.monthly-report .cover.compact h1{font-size:38px;margin:4mm 0}.monthly-report .cover.compact .eyebrow{margin-top:8mm}.monthly-report .cover.compact .subtitle{font-size:17px;margin-bottom:4mm}.monthly-report .cover.compact .cover-introduction{padding:4mm 5mm}.monthly-report .cover.compact .cover-introduction p{font-size:12px}.monthly-report .cover.compact .takeaway{font-size:13px;padding:3mm 4mm}
.complement-label{font-size:10px!important;color:var(--muted);margin-bottom:2mm}.has-mixed .chart{margin-bottom:2mm}.has-mixed .chart svg{max-height:135px}.has-mixed .metrics{margin-bottom:3mm}.has-mixed .metric{padding:2mm 3mm}.has-mixed .value{font-size:24px}.has-mixed .context{margin-top:1mm}
/* Monthly fitting overrides must outrank the larger editorial typography. */
.monthly-report .sheet:not(.cover):not(.sources-page).compact p,.monthly-report .sheet:not(.cover):not(.sources-page).compact li{font-size:12.5px;line-height:1.35}
.monthly-report .sheet:not(.cover).compact .notes{font-size:9px!important;line-height:1.3;margin-bottom:1mm}
.monthly-report .sheet:not(.cover).compact h1{font-size:26px;line-height:1.12;margin:3mm 0}
.monthly-report .sheet:not(.cover).compact .metrics{gap:3mm;margin-bottom:3mm}
.monthly-report .sheet:not(.cover).compact .metric{padding:2.5mm 3mm}
.monthly-report .sheet:not(.cover).compact .value{font-size:25px;margin-bottom:1mm}
.monthly-report .sheet:not(.cover).compact .label{font-size:11px;line-height:1.3}
.monthly-report .sheet:not(.cover).compact .context{font-size:9.5px;line-height:1.3;margin-top:1mm}
.monthly-report .sheet:not(.cover).compact .bullets{gap:3mm;margin-bottom:3mm}
.monthly-report .sheet:not(.cover).compact .bullets li{padding:2mm 3mm;margin-bottom:0}
.monthly-report .sheet:not(.cover).compact .footer{font-size:9px;margin-top:3mm;padding-top:2mm}
.monthly-report .sheet:not(.cover):not(.sources-page).compact-tight p,.monthly-report .sheet:not(.cover):not(.sources-page).compact-tight li{font-size:12px;line-height:1.32}
.monthly-report .sheet:not(.cover).compact-tight{padding:8mm 14mm}
.monthly-report .sheet:not(.cover).compact-tight .eyebrow{margin-top:3mm}
.monthly-report .sheet:not(.cover).compact-tight .metrics{margin-bottom:2mm}
.monthly-report .sheet:not(.cover).compact-tight p{margin-bottom:1.5mm}
.monthly-report .sheet:not(.cover).compact-tight .takeaway{padding:2mm 3mm}
.monthly-report .sheet:not(.cover).compact-tight .footer{margin-top:2mm;padding-top:2mm}

@page{size:A4 landscape;margin:0}@media print{html,body{background:white}.sheet{margin:0;box-shadow:none;break-after:page;page-break-after:always}.sheet:last-child{break-after:auto;page-break-after:auto}*{-webkit-print-color-adjust:exact;print-color-adjust:exact}p{orphans:3;widows:3}h1,h3{break-after:avoid}
.monthly-report .sheet{height:209mm;min-height:209mm;break-inside:avoid;page-break-inside:avoid}
.monthly-report .sheet.cover{height:210mm;min-height:210mm}
.monthly-report .footer{break-before:avoid;page-break-before:avoid}
}
`;

// Rendering also accepts a live Touch notebook: never invent a saved report version.
export type RenderableDocument = Omit<ProductionDocument, "sources"> & {
  sources: (Omit<ProductionDocument["sources"][number], "report_id" | "report_version"> & {
    report_id?: string; report_version?: number;
  })[];
};
export function buildDocumentHtml(document: RenderableDocument, filename?: string | null, language: "fr" | "en" = "fr", touchPresentation = false, sourceMetadata: ProductionSourceMetadata = {}, consolidateSources = false): string {
  const monthlyReport = consolidateSources && !touchPresentation;
  const expertReport = monthlyReport && document.pages.some(page => /\bexpert\b/i.test(page.eyebrow));
  const monthlyLabel = language === "en"
    ? `Monthly Report${expertReport ? " · Expert" : ""}`
    : `Rapport mensuel${expertReport ? " · Expert" : ""}`;
  const known = new Map(document.sources.map(source => [source.id, source]));
  const used = new Set(document.pages.flatMap(page => page.source_ids));
  const groups = new Map<string, { ids: string[]; label: string; version: number | undefined; contentId: string | null }>();
  for (const source of document.sources.filter(item => used.has(item.id))) {
    const key = source.content_id || (touchPresentation ? `touch-evidence:${source.id}` : `${source.report_id}:${source.report_version}:report`);
    const existing = groups.get(key);
    if (existing) existing.ids.push(source.id);
    else groups.set(key, { ids: [source.id], label: source.label, version: source.report_version, contentId: source.content_id });
  }
  const bibliographyEntries = Array.from(groups.values());
  // Monthly reports replace the generated source-register page with the real
  // bibliography. Other consumers retain their existing method-page rendering.
  // Bounded groups keep long titles and many citations readable at print size.
  const chunks: typeof bibliographyEntries[] = [];
  let chunk: typeof bibliographyEntries = [];
  let weight = 0;
  for (const entry of bibliographyEntries) {
    const size = entry.label.length + entry.ids.join(" ").length + 70;
    if (chunk.length && (chunk.length >= 15 || weight + size > 2200)) {
      chunks.push(chunk); chunk = []; weight = 0;
    }
    chunk.push(entry); weight += size;
  }
  if (chunk.length) chunks.push(chunk);
  const composed: { page: DocumentPage; entries: typeof bibliographyEntries }[] =
    document.pages.filter(page => !consolidateSources || !chunks.length || page.layout !== "SOURCES")
      .map(page => ({ page, entries: [] }));
  chunks.forEach((entries, index) => composed.push({
    page: {
      page_id: `bibliography-${index + 1}`, layout: "SOURCES",
      title: language === "en" ? "Documentary references" : "Références documentaires", eyebrow: `${language === "en" ? "Bibliography" : "Bibliographie"} · ${index + 1}/${chunks.length}`,
      paragraphs: [], bullets: [], metrics: [], chart: null, takeaway: "",
      cautions: [], source_ids: [],
    }, entries,
  }));
  return `<!doctype html><html lang="${language}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${escape(filename ? filename.replace(/\.pdf$/i, "") : document.title)}</title><style>${STYLES}</style></head><body class="${monthlyReport ? "monthly-report" : ""}">${composed.map(({ page, entries }, index: number) => {
    const cover = page.layout === "COVER";
    const sources = page.layout === "SOURCES";
    // Separate a recognizable period suffix visually without changing
    // the document title, saved data, or PDF filename.
    const titlePeriod = document.title.match(/^(.*?)\s*(?::|—|–|-)\s*((?:Q[1-4]|T[1-4])\s+\d{4}|\d{4}-\d{2})\s*$/i);
    const coverTitle = titlePeriod
      ? `${escape(titlePeriod[1])}<span class="cover-period">${escape(titlePeriod[2])}</span>`
      : escape(document.title);
    const chart = page.chart ? chartHtml(page.chart) : "";
    const metrics = page.metrics.length ? `${page.chart ? `<p class="complement-label">${language === "en" ? "Additional indicators - outside the chart series" : "Indicateurs complémentaires — hors série graphique"}</p>` : ""}<div class="metrics">${page.metrics.map(metric => `<div class="metric"><div class="value">${escape(metric.display_value)}</div><div class="label">${escape(metric.label)}</div><div class="context">${escape(metric.context)} [${escape(metric.source_id)}]</div></div>`).join("")}</div>` : "";
    const visual = chart + metrics;
    const paragraphs = page.paragraphs.map(text => `<p>${escape(text)}</p>`).join("");
    const bullets = page.bullets.length ? `<ul class="${page.layout === "SUMMARY" || page.layout === "IMPLICATIONS" ? "bullets" : ""}">${page.bullets.map(text => `<li>${escape(text)}</li>`).join("")}</ul>` : "";
    const bibliography = entries.length ? `<ul class="bibliography">${entries.map(source => {
      const metadata = source.contentId ? sourceMetadata[source.contentId] : undefined;
      const analysis = source.contentId ? `https://www.getcurator.ai/feed?analysis_id=${encodeURIComponent(source.contentId)}` : null;
      const original = safeUrl(metadata?.url);
      const label = escape(metadata?.title || metadata?.original_title || source.label);
      const sourceName = metadata?.source_name ? escape(metadata.source_name) : "";
      const publication = metadata?.publication_day ? escape(metadata.publication_day)
        : metadata?.published_at ? escape(metadata.published_at.slice(0, 10)) : "";
      const origin = sourceName ? (original ? `<a href="${escape(original)}" target="_blank" rel="noopener noreferrer">${sourceName}</a>` : sourceName)
        : original ? `<a href="${escape(original)}" target="_blank" rel="noopener noreferrer">${language === "en" ? "Original source" : "Source originale"}</a>` : "";
      return `<li><span class="source-label">${source.ids.map(id => `[${escape(id)}]`).join(" ")} ${analysis ? `<a href="${escape(analysis)}" target="_blank" rel="noopener noreferrer">${label}</a>` : label}</span><br><span class="source-report">${[origin, publication].filter(Boolean).join(" · ") || (language === "en" ? "Referenced source" : "Source référencée")}</span></li>`;
    }).join("")}</ul>` : "";
    const citations = page.source_ids.filter(id => known.has(id)).map(id => `[${escape(id)}]`).join(" ");
    return `<section class="sheet ${cover ? "cover" : ""} ${sources ? "sources-page" : ""} ${page.layout === "SUMMARY" ? "summary-page" : ""} ${visual ? "has-visual" : ""} ${page.chart && page.metrics.length ? "has-mixed" : ""}" data-page="${index + 1}"><div class="header"><div class="brand"><span>✦</span>GetCurator</div><div class="tagline">Bringing clarity to complexity</div></div><div class="eyebrow">${escape(monthlyReport && cover ? monthlyLabel + (/provisional|provisoire/i.test(page.eyebrow) ? (language === "en" ? " · Provisional" : " · Provisoire") : "") : page.eyebrow || (touchPresentation ? "Touch" : cover ? (language === "en" ? "Autonomous report" : "Rapport autonome") : (language === "en" ? "Analysis & implications" : "Analyse & perspectives")))}</div><h1>${cover ? coverTitle : escape(page.title)}</h1>${cover ? `<p class="subtitle">${escape(document.subtitle)}</p>` : ""}${visual}${cover && paragraphs ? `<div class="cover-introduction">${paragraphs}</div>` : paragraphs}${bullets}${page.takeaway ? `<p class="takeaway" style="color:#142333;background-color:#eaf5f2">${escape(page.takeaway)}</p>` : ""}${bibliography}${citations && !sources ? `<p class="notes">Sources : ${citations}</p>` : ""}${page.cautions.map(caution => `<p class="notes">${escape(caution)}</p>`).join("")}<div class="footer"><span>GETCURATOR · ${touchPresentation ? (language === "fr" ? "TOUCH · PRÉSENTATION" : "TOUCH · PRESENTATION") : monthlyReport ? escape(monthlyLabel.toUpperCase()) : (language === "en" ? "AUTONOMOUS REPORT" : "RAPPORT AUTONOME")}</span><span>${String(index + 1).padStart(2, "0")}</span></div></section>`;
  }).join("")}</body></html>`;
}

export function fitProductionDocumentLayout(doc: Document): { count: number; overflow: number[] } {
  const sheets = Array.from(doc.querySelectorAll<HTMLElement>(".sheet"));
  const monthly = doc.body.classList.contains("monthly-report");
  const view = doc.defaultView;
  const exceeds = (sheet: HTMLElement) => {
    const box = sheet.getBoundingClientRect();
    const pageHeight = box.width * 210 / 297;
    if (!monthly) return box.height > pageHeight + 3 || sheet.scrollWidth > sheet.clientWidth + 2;
    // min-height includes unused white space: inspect the actual last block,
    // including the footer and final cautions, rather than the sheet alone.
    const style = view?.getComputedStyle(sheet);
    const bottomPadding = parseFloat(style?.paddingBottom || "0") || 0;
    const bottomBorder = parseFloat(style?.borderBottomWidth || "0") || 0;
    let contentBottom = 0;
    let horizontal = sheet.scrollWidth > sheet.clientWidth + 2;
    for (const child of Array.from(sheet.children) as HTMLElement[]) {
      const rect = child.getBoundingClientRect();
      contentBottom = Math.max(contentBottom, rect.top - box.top + Math.max(rect.height, child.scrollHeight));
      horizontal = horizontal || child.scrollWidth > child.clientWidth + 2;
    }
    // Reserve ~1.6 mm for print rounding and the 209 mm print composition.
    // The full-height cover has a separately fitted flex footer.
    const limit = sheet.classList.contains("cover") ? pageHeight + 0.5 : pageHeight - 6;
    return horizontal || contentBottom + bottomPadding + bottomBorder > limit;
  };
  for (const sheet of sheets) {
    sheet.classList.remove("compact", "compact-tight");
    if (exceeds(sheet)) sheet.classList.add("compact");
    if (monthly && !sheet.classList.contains("cover") && exceeds(sheet)) sheet.classList.add("compact-tight");
  }
  return { count: sheets.length, overflow: sheets.filter(exceeds).map(sheet => Number(sheet.dataset.page) || sheets.indexOf(sheet) + 1) };
}

export default function ProductionDocumentPreview({ document, exportContext, sourceMetadata = {}, lockExportContext = false, consolidateSources }: {
  document: ProductionDocument; exportContext?: PdfExportContext;
  sourceMetadata?: ProductionSourceMetadata; lockExportContext?: boolean; consolidateSources?: boolean;
}) {
  const [naming, setNaming] = useState<PdfExportContext>(() => exportContext || {
    subject: document.title, language: "fr", periodStart: "", periodEnd: "",
  });
  const filename = productionPdfFilename(naming);
  const frame = useRef<HTMLIFrameElement>(null);
  const [overflow, setOverflow] = useState<number[]>([]);
  const [checkedHtml, setCheckedHtml] = useState("");
  const combineSources = consolidateSources ?? /^Monthly(?:-|\s)/i.test(naming.subject);
  const usedSources = new Set(document.pages.flatMap(page => page.source_ids));
  const hasBibliography = document.sources.some(source => usedSources.has(source.id));
  const editorialPageCount = document.pages.filter(page =>
    !combineSources || !hasBibliography || page.layout !== "SOURCES").length;
  const [printedPages, setPrintedPages] = useState(editorialPageCount);
  const html = useMemo(() => buildDocumentHtml(document, filename, naming.language, false, sourceMetadata, combineSources), [document, filename, naming.language, sourceMetadata, combineSources]);
  const printable = checkedHtml === html && Boolean(filename) && (!combineSources || overflow.length === 0);

  async function checkLayout() {
    const doc = frame.current?.contentDocument;
    if (!doc) return;
    await doc.fonts.ready;
    if (frame.current?.contentDocument !== doc) return;
    const result = fitProductionDocumentLayout(doc);
    setPrintedPages(result.count);
    setOverflow(result.overflow);
    setCheckedHtml(html);
  }

  async function printDocument() {
    const child = frame.current?.contentWindow;
    if (!child || !filename || !printable) return;
    const doc = child.document;
    await doc.fonts.ready;
    if (frame.current?.contentDocument !== doc) return;
    const result = fitProductionDocumentLayout(doc);
    setOverflow(result.overflow);
    if (combineSources && result.overflow.length) return;
    const previousTitle = window.document.title;
    const printTitle = filename.replace(/\.pdf$/i, "");
    const restore = () => {
      window.document.title = previousTitle;
      window.removeEventListener("afterprint", restore);
      child.removeEventListener("afterprint", restore);
    };
    window.document.title = printTitle;
    child.document.title = printTitle;
    window.addEventListener("afterprint", restore);
    child.addEventListener("afterprint", restore);
    try { child.focus(); child.print(); } catch (error) { restore(); throw error; }
  }

  return <section className="rounded-xl border bg-white p-6 space-y-4">
    <h2 className="text-lg font-semibold">Rapport GetCurator — compositions génériques</h2>
    <p className="text-sm text-gray-600">{editorialPageCount} pages éditoriales{checkedHtml === html && printedPages > editorialPageCount ? ` + ${printedPages - editorialPageCount} page(s) de bibliographie` : ""} · A4 paysage · modèle {document.template}. Les contrôles de structure et de provenance ne remplacent pas la relecture des interprétations.</p>
    {overflow.length > 0 && <p role="alert" className="rounded bg-amber-50 p-3 text-amber-900">Débordement sur les pages {overflow.join(", ")}. {combineSources ? "Export suspendu : le contenu, les réserves et le pied de page doivent tenir ensemble." : "Export autorisé : vérifiez le résultat dans l’aperçu d’impression."}</p>}
    <fieldset disabled={lockExportContext} className="grid gap-3 rounded-lg border p-4 sm:grid-cols-2">
      <legend className="px-1 text-sm font-medium">Nom du fichier PDF</legend>
      <label className="text-sm">Sujet<input className="mt-1 w-full rounded border px-3 py-2" value={naming.subject} maxLength={250} onChange={e => setNaming(current => ({ ...current, subject: e.target.value }))} /></label>
      <label className="text-sm">Langue<select className="mt-1 w-full rounded border px-3 py-2" value={naming.language} onChange={e => setNaming(current => ({ ...current, language: e.target.value as "fr" | "en" }))}><option value="fr">FR</option><option value="en">EN</option></select></label>
      <label className="text-sm">Début de période<input type="date" className="mt-1 w-full rounded border px-3 py-2" value={naming.periodStart} onChange={e => setNaming(current => ({ ...current, periodStart: e.target.value }))} /></label>
      <label className="text-sm">Fin de période<input type="date" className="mt-1 w-full rounded border px-3 py-2" value={naming.periodEnd} onChange={e => setNaming(current => ({ ...current, periodEnd: e.target.value }))} /></label>
      <p className="break-all text-xs text-slate-600 sm:col-span-2">{filename || "Renseignez un sujet et une période valide pour nommer le PDF."}</p>
    </fieldset>
    <button type="button" disabled={!printable} className="rounded bg-ratecard-blue px-4 py-2 text-white disabled:opacity-50" onClick={printDocument}>Imprimer / Enregistrer en PDF</button>
    <p className="text-xs text-gray-500">Choisir A4 paysage, arrière-plans activés et en-têtes/pieds de page du navigateur désactivés. Vérifier l’aperçu d’impression.</p>
    <iframe ref={frame} title="Document GetCurator" srcDoc={html} onLoad={checkLayout} sandbox="allow-same-origin allow-modals" className="h-[800px] w-full rounded border" />
    <details><summary className="cursor-pointer">Contrôle éditorial et traçabilité — hors impression</summary>
      <ul className="mt-3 list-disc pl-5 text-sm">{document.review_notes.map((note, i) => <li key={i}>{note}</li>)}</ul>
      <pre className="mt-3 whitespace-pre-wrap break-words text-xs">{JSON.stringify(document.sources, null, 2)}</pre>
    </details>
  </section>;
}
