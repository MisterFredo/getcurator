import { buildDocumentHtml } from "@/components/admin/production/ProductionDocumentPreview";
import type { ProductionDocument } from "@/types/production-document";
const STYLES = `
.sheet{height:210mm;min-height:210mm;display:flex;flex-direction:column;padding:11mm 15mm;overflow:visible}
.header,.eyebrow,h1,.subtitle,.footer{flex:none}.header{padding-bottom:4mm}
.eyebrow{margin-top:4mm;font-size:11px}h1{font-size:30px;line-height:1.15;margin:3mm 0 5mm;overflow-wrap:anywhere}
.editorial-body{flex:1;min-height:0}.editorial-body p,.editorial-body li{font-size:17px;line-height:1.45;overflow-wrap:anywhere}
.editorial-body>p{margin-bottom:4mm}.editorial-body ul{margin-bottom:4mm}.editorial-body .bullets{gap:4mm}
.editorial-body .bullets li{padding:4mm}.editorial-body .takeaway{font-size:17px;margin-top:4mm}
.editorial-body .chart .context,.editorial-body .chart .chart-note{font-size:11px;line-height:1.4}.editorial-body .chart h3{font-size:14px;line-height:1.3}
.editorial-body .notes{font-size:11px;line-height:1.35;margin-bottom:2mm}.footer{margin-top:4mm;font-size:10px;padding-top:3mm}
.cover h1{font-size:42px}.cover .eyebrow{margin-top:8mm}.cover .subtitle{font-size:21px}.cover .cover-introduction p{font-size:17px}
.cover .footer{margin-top:4mm}.editorial-body .bibliography{columns:2}.editorial-body .bibliography li{font-size:12px;line-height:1.4}
.sheet.compact .editorial-body p,.sheet.compact .editorial-body li{font-size:15px;line-height:1.35}
.sheet.compact h1{font-size:27px}.sheet.compact .editorial-body .chart .context,.editorial-body .chart .chart-note{font-size:11px;line-height:1.4}.editorial-body .chart h3{font-size:14px;line-height:1.3}
.editorial-body .notes{font-size:10px}
.editorial-body .chart,.editorial-body li{break-inside:avoid}
@media print{.sheet{height:210mm;break-inside:avoid;margin:0}.editorial-body{min-height:0}}
`;
export function buildTouchEditorialHtml(document: ProductionDocument, filename: string, language: "fr" | "en") {
  return buildDocumentHtml(document,filename,language,true).replace("</style>",STYLES+"</style>");
}

type FlowItem = { node: HTMLElement; list?: HTMLElement; ordinal?: number };
const CHROME = ".header,.eyebrow,h1,.subtitle,.footer";

export function checkTouchEditorialLayout(doc: Document) {
  const fr = doc.documentElement.lang !== "en";
  const originals = Array.from(doc.querySelectorAll<HTMLElement>(".sheet"));
  const wrap = (sheet: HTMLElement): HTMLElement => {
    const existing = sheet.querySelector<HTMLElement>(":scope > .editorial-body");
    if (existing) return existing;
    const body = doc.createElement("div");
    body.className = "editorial-body";
    for (const child of Array.from(sheet.children)) {
      if (!child.matches(CHROME)) body.appendChild(child);
    }
    sheet.insertBefore(body, sheet.querySelector(":scope > .footer"));
    return body;
  };
  const fits = (sheet: HTMLElement, body: HTMLElement) =>
    body.scrollHeight <= body.clientHeight + 2
    && body.scrollWidth <= body.clientWidth + 2
    && sheet.scrollHeight <= sheet.clientHeight + 2
    && sheet.scrollWidth <= sheet.clientWidth + 2;
  const compactIfNeeded = (sheet: HTMLElement, body: HTMLElement) => {
    sheet.classList.remove("compact");
    if (!fits(sheet, body)) sheet.classList.add("compact");
  };
  const isCitation = (node: HTMLElement) => node.classList.contains("notes")
    && /^\s*Sources?\s*:/i.test(node.textContent || "");
  const updateVisual = (sheet: HTMLElement, body: HTMLElement) => {
    sheet.classList.toggle("has-visual", !!body.querySelector(".chart,.metrics"));
    sheet.classList.toggle("has-mixed", !!body.querySelector(".chart") && !!body.querySelector(".metrics"));
  };

  for (const sheet of originals) {
    const body = wrap(sheet);
    compactIfNeeded(sheet, body);
    if (fits(sheet, body) || sheet.classList.contains("cover")) continue;

    const references = Array.from(body.children).filter(node => isCitation(node as HTMLElement)) as HTMLElement[];
    const flow: FlowItem[] = [];
    for (const child of Array.from(body.children) as HTMLElement[]) {
      if (isCitation(child)) continue;
      if (["UL", "OL"].includes(child.tagName) && child.children.length
          && Array.from(child.children).every(item => item.tagName === "LI")) {
        let ordinal = Number(child.getAttribute("start") || "1");
        for (const item of Array.from(child.children)) {
          const explicit = item.getAttribute("value");
          if (explicit !== null) ordinal = Number(explicit);
          flow.push({ node: item as HTMLElement, list: child, ordinal: child.tagName === "OL" ? ordinal : undefined });
          ordinal += 1;
        }
      } else flow.push({ node: child });
    }
    // All nodes remain referenced in flow. Only citation lines are repeated.
    body.replaceChildren();
    for (const reference of references) body.appendChild(reference);
    let current = sheet;
    let currentBody = body;
    let placed = 0;
    let continuations = 0;
    let listContainers = new Map<HTMLElement, HTMLElement>();
    const heading = sheet.querySelector(":scope > .eyebrow");
    const originalEyebrow = sheet.dataset.editorialOriginalEyebrow ?? heading?.textContent ?? "";
    sheet.dataset.editorialOriginalEyebrow = originalEyebrow;

    const newPage = () => {
      const continuation = sheet.cloneNode(false) as HTMLElement;
      continuation.removeAttribute("id");
      continuation.classList.add("compact");
      continuation.dataset.editorialContinuation = "true";
      for (const child of Array.from(sheet.children)) {
        if (child.matches(CHROME)) continuation.appendChild(child.cloneNode(true));
      }
      current.after(continuation);
      current = continuation;
      currentBody = wrap(current);
      for (const reference of references) currentBody.appendChild(reference.cloneNode(true));
      const eyebrow = current.querySelector(":scope > .eyebrow");
      if (eyebrow) eyebrow.textContent = `${originalEyebrow}${originalEyebrow ? " · " : ""}${fr ? "Suite" : "Continued"}`;
      listContainers = new Map();
      placed = 0;
      continuations += 1;
    };
    const append = (item: FlowItem) => {
      if (!item.list) {
        currentBody.insertBefore(item.node, currentBody.querySelector(":scope > .notes[data-editorial-citation]"));
        return;
      }
      let container = listContainers.get(item.list);
      if (!container) {
        container = item.list.cloneNode(false) as HTMLElement;
        if (item.ordinal !== undefined) container.setAttribute("start", String(item.ordinal));
        currentBody.insertBefore(container, currentBody.querySelector(":scope > .notes[data-editorial-citation]"));
        listContainers.set(item.list, container);
      }
      container.appendChild(item.node);
    };
    const detach = (item: FlowItem) => {
      item.node.remove();
      if (item.list) {
        const container = listContainers.get(item.list);
        if (container && !container.children.length) { container.remove(); listContainers.delete(item.list); }
      }
    };
    // Mark references for insertion anchors, including their continuation clones.
    for (const reference of references) reference.dataset.editorialCitation = "true";

    for (let index = 0; index < flow.length;) {
      const item = flow[index];
      append(item);
      updateVisual(current, currentBody);
      if (fits(current, currentBody)) { placed += 1; index += 1; continue; }
      if (placed && continuations < 32) {
        detach(item);
        updateVisual(current, currentBody);
        compactIfNeeded(current, currentBody);
        newPage();
        continue;
      }
      // A single plain-text paragraph/list item may itself exceed a page.
      // Split only at existing whitespace; preserve every character and class.
      const text = item.node.textContent || "";
      if (["P", "LI"].includes(item.node.tagName) && !item.node.children.length
          && !item.node.classList.contains("notes") && !item.node.classList.contains("takeaway")
          && continuations < 32) {
        const boundaries: number[] = [];
        const whitespace = /\s+/g;
        let match: RegExpExecArray | null;
        while ((match = whitespace.exec(text)) !== null) {
          const end = match.index + match[0].length;
          if (end < text.length) boundaries.push(end);
        }
        let low = 0, high = boundaries.length - 1, best = -1;
        while (low <= high) {
          const middle = Math.floor((low + high) / 2);
          item.node.textContent = text.slice(0, boundaries[middle]);
          if (fits(current, currentBody)) { best = middle; low = middle + 1; }
          else high = middle - 1;
        }
        if (best >= 0) {
          const cut = boundaries[best];
          item.node.textContent = text.slice(0, cut);
          const remainder = item.node.cloneNode(false) as HTMLElement;
          remainder.removeAttribute("id");
          remainder.textContent = text.slice(cut);
          flow.splice(index + 1, 0, { node: remainder, list: item.list, ordinal: item.ordinal });
          placed += 1;
          index += 1;
          continue;
        }
        item.node.textContent = text;
      }
      // Oversized charts, marked-up indivisible blocks or impossible headers
      // remain intact and visible in overflow. Never loop or enable truncation.
      for (let rest = index + 1; rest < flow.length; rest += 1) append(flow[rest]);
      break;
    }
    updateVisual(current, currentBody);
    compactIfNeeded(current, currentBody);
  }
  const sheets = Array.from(doc.querySelectorAll<HTMLElement>(".sheet"));
  const overflow: number[] = [];
  sheets.forEach((sheet, index) => {
    const body = wrap(sheet);
    updateVisual(sheet, body);
    compactIfNeeded(sheet, body);
    if (!fits(sheet, body)) overflow.push(index + 1);
    sheet.dataset.page = String(index + 1);
    const label = sheet.querySelector(".footer span:last-child");
    if (label) label.textContent = `${index + 1} / ${sheets.length}`;
  });
  return { count: sheets.length, overflow };
}
