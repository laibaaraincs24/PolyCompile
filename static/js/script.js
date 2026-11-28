// ==========================================
// POLYCOMPILE - INTERACTIVE FRONTEND
// ==========================================

const compileButton = document.getElementById("compileButton");
const languageSelect = document.getElementById("language");
const codeEditor = document.getElementById("codeEditor");
const lineNumbers = document.querySelector(".line-numbers");
const exampleButton = document.getElementById("exampleButton");
const clearButton = document.getElementById("clearButton");
const status = document.getElementById("status");
const languageCards = document.querySelectorAll(".language-card");
const pipelineStages = document.querySelectorAll(".pipeline-stage");
const pipelineStageTitle = document.getElementById("pipelineStageTitle");
const pipelineStageDescription = document.getElementById("pipelineStageDescription");
const pipelineStageOutput = document.getElementById("pipelineStageOutput");
const pipelineStageBadge = document.getElementById("pipelineStageBadge");
const downloadReportButton = document.getElementById("downloadReportButton");
const runTestsButton = document.getElementById("runTestsButton");
const runCodeButton = document.getElementById("runCodeButton");

let compilationStages = [];
let latestCompilation = null;

const examples = {
    python: `def factorial(n):
    if n <= 1:
        return 1
    return n * factorial(n - 1)

values = [1, 2, 3, 4, 5]
for value in values:
    print(value, factorial(value))
`,
    c: `#include <stdio.h>

int main() {
    int sum = 0;

    // for loop: add 1..5
    for (int i = 1; i <= 5; i++) {
        sum += i;
        printf("i = %d, running sum = %d\\n", i, sum);
    }

    // while loop: count down
    int n = 3;
    while (n > 0) {
        printf("n = %d\\n", n);
        n--;
    }

    // do-while loop: runs at least once
    int x = 10;
    do {
        printf("x = %d\\n", x);
        x++;
    } while (x < 10);

    return 0;
}
`,
    cpp: `#include <iostream>
using namespace std;

int main() {
    int sum = 0;

    // for loop: add 1..5
    for (int i = 1; i <= 5; i++) {
        sum += i;
        cout << "i = " << i << ", running sum = " << sum << endl;
    }

    // while loop: count down
    int n = 3;
    while (n > 0) {
        cout << "n = " << n << endl;
        n--;
    }

    // do-while loop: runs at least once
    int x = 10;
    do {
        cout << "x = " << x << endl;
        x++;
    } while (x < 10);

    return 0;
}
`,
    java: `public class Main {
    static int square(int value) { return value * value; }
    public static void main(String[] args) {
        int[] values = {1, 2, 3, 4, 5};
        for (int value : values) {
            System.out.println(value + " squared = " + square(value));
        }
    }
}
`,
    javascript: `const values = [1, 2, 3, 4, 5];
const square = value => value * value;
for (const value of values) {
    console.log(value, "squared =", square(value));
}
`
};

function selectLanguage(language) {
    languageSelect.value = language;
    languageCards.forEach(card => {
        card.classList.toggle("selected-language", card.dataset.language === language);
    });
    const fileName = document.querySelector(".file-name");
    if (fileName) fileName.textContent = language + ".code";
    status.textContent = language.toUpperCase() + " selected. Ready to compile.";
}

languageCards.forEach(card => card.addEventListener("click", () => {
    if (card.dataset.language) selectLanguage(card.dataset.language);
}));
languageSelect.addEventListener("change", () => selectLanguage(languageSelect.value));

let errorLineMarker = null;   // source line that stopped the compiler (set by visualizer.js)
function updateLineNumbers() {
    const count = codeEditor.value.split("\n").length;
    lineNumbers.innerHTML = Array.from({ length: count }, (_, i) =>
        (errorLineMarker === i + 1) ? `<span class="gutter-error" title="Compilation stopped here">${i + 1}</span>` : (i + 1)
    ).join("<br>");
}
codeEditor.addEventListener("input", () => { if (errorLineMarker !== null) { errorLineMarker = null; } updateLineNumbers(); });
codeEditor.addEventListener("scroll", () => { lineNumbers.scrollTop = codeEditor.scrollTop; });
updateLineNumbers();

if (exampleButton) exampleButton.addEventListener("click", () => {
    const kind = (document.getElementById("exampleKind") || {}).value || "valid";
    const lang = languageSelect.value;
    codeEditor.value = (kind !== "valid" && window.EXAMPLE_VARIANTS && window.EXAMPLE_VARIANTS[lang] && window.EXAMPLE_VARIANTS[lang][kind])
        || examples[lang] || "";
    errorLineMarker = null;
    updateLineNumbers();
    status.textContent = "Example loaded for " + languageSelect.value.toUpperCase();
});

if (clearButton) clearButton.addEventListener("click", () => {
    codeEditor.value = "";
    updateLineNumbers();
    latestCompilation = null;
    resetPipeline();
    resetResults();
    status.textContent = "Editor cleared.";
    codeEditor.focus();
});

codeEditor.addEventListener("keydown", event => {
    if (event.key === "Tab") {
        event.preventDefault();
        const start = codeEditor.selectionStart, end = codeEditor.selectionEnd;
        codeEditor.setRangeText("    ", start, end, "end");
        updateLineNumbers();
    } else if (event.key === "Enter") {
        const before = codeEditor.value.slice(0, codeEditor.selectionStart);
        const indent = (before.split("\n").pop().match(/^\s*/) || [""])[0];
        if (indent) {
            event.preventDefault();
            codeEditor.setRangeText("\n" + indent, codeEditor.selectionStart, codeEditor.selectionEnd, "end");
            updateLineNumbers();
        }
    }
});

function resetResults() {
    ["tokensOutput", "astOutput", "symbolOutput", "tacOutput", "optimizedOutput", "targetCodeOutput"].forEach(id => {
        const element = document.getElementById(id);
        if (element) element.textContent = "Compile your code to see results.";
    });
    ["tokenTableOutput", "symbolTableOutput", "optimizationReportOutput"].forEach(id => {
        const element = document.getElementById(id);
        if (element) element.replaceChildren();
    });
    ["tacView", "optimizedView", "targetView"].forEach(id => { const el = document.getElementById(id); if (el) el.remove(); });
    document.querySelectorAll(".opt-bar").forEach(el => el.remove());
    const tree = document.getElementById("astTree");
    if (tree) tree.textContent = "Compile your code to visualize its AST.";
    const summary = ["summaryTokens", "summaryStatements", "summarySymbols", "summaryInstructions"];
    summary.forEach(id => { const el = document.getElementById(id); if (el) el.textContent = "—"; });
}

// ---- Rich cell helpers (pills, code chips, badges) ----------------------
function pill(text, group, key) {
    const el = document.createElement("span");
    el.className = "cell-pill"; el.dataset[group] = String(key ?? text).toLowerCase();
    el.textContent = text ?? "—"; return el;
}
function codeChip(text) { const el = document.createElement("code"); el.className = "cell-code"; el.textContent = text ?? "—"; return el; }
function numBadge(text) { const el = document.createElement("span"); el.className = "cell-num"; el.textContent = text ?? "—"; return el; }
function yesNo(value) {
    const el = document.createElement("span");
    const yes = value === "Yes";
    el.className = "cell-flag " + (value === "—" ? "na" : yes ? "yes" : "no");
    el.textContent = value === "—" ? "—" : (yes ? "✓ Yes" : "✕ No"); return el;
}
const TOKEN_COLUMNS = [
    { key: "value", label: "Code", render: v => codeChip(v) },
    { key: "type", label: "Token type", render: v => pill(v, "tok") },
    { key: "line", label: "Line", render: v => numBadge(v) },
    { key: "column", label: "Col", render: v => numBadge(v) }
];

function buildCodeView(lines, compareWith) {
    const view = document.createElement("div"); view.className = "code-view";
    const known = compareWith ? new Set(compareWith) : null;
    (lines && lines.length ? lines : ["(no instructions generated)"]).forEach((raw, i) => {
        const text = String(raw);
        const row = document.createElement("div"); row.className = "cv-row";
        if (known && !known.has(text)) row.classList.add("cv-changed");
        const no = document.createElement("span"); no.className = "cv-no"; no.textContent = String(i + 1);
        const code = document.createElement("span"); code.className = "cv-code";
        const trimmed = text.trim();
        if (trimmed.startsWith(";") || trimmed.startsWith("//")) { code.classList.add("cv-comment"); code.textContent = text; }
        else if (/^[A-Za-z_]\w*:$/.test(trimmed)) { code.classList.add("cv-label"); code.textContent = text; }
        else {
            const indent = text.match(/^\s*/)[0];
            if (indent) code.appendChild(document.createTextNode(indent));
            const rx = /("(?:[^"\\]|\\.)*")|\b(IF_FALSE|IF_TRUE|GOTO|RETURN|CALL|FUNCTION_BEGIN|FUNCTION_END|MODULE_BEGIN|MODULE_END|FUNC|PUSH|POP|STORE|LOAD|JMP|JZ|JNZ|PRINTF|PRINT|ITER_INIT|ITER_NEXT|AS|EVAL|LABEL|HALT|CMP_\w+|JUMP\w*|EXPR_\w+|DECLARE|FOR|WHILE|ASSIGN)\b|\b(t\d+)\b|(\b\d+(?:\.\d+)?\b)|\b(ADD|SUB|MULT|DIV|MOD|LT|LTE|GT|GTE|EQ|NEQ|AND|OR|NOT)\b/g;
            let last = 0, m; const body = text.slice(indent.length);
            while ((m = rx.exec(body))) {
                if (m.index > last) code.appendChild(document.createTextNode(body.slice(last, m.index)));
                const span = document.createElement("span");
                span.className = m[1] ? "cv-str" : m[2] ? "cv-op" : m[3] ? "cv-tmp" : m[4] ? "cv-num" : "cv-opr";
                span.textContent = m[0]; code.appendChild(span); last = rx.lastIndex;
            }
            if (last < body.length) code.appendChild(document.createTextNode(body.slice(last)));
        }
        row.append(no, code); view.appendChild(row);
    });
    return view;
}

function placeCodeView(preId, lines, compareWith, viewId) {
    const pre = document.getElementById(preId); if (!pre) return;
    const host = pre.closest("details.technical-details") || pre;
    let view = document.getElementById(viewId);
    if (view) view.remove();
    view = buildCodeView(lines, compareWith); view.id = viewId;
    host.parentNode.insertBefore(view, host);
}

function addStripBefore(containerId, entries) {
    const container = document.getElementById(containerId);
    if (!container || !entries.length) return;
    const strip = document.createElement("div"); strip.className = "pill-strip";
    entries.forEach(([label, count, group]) => {
        const item = document.createElement("span"); item.className = "pill-strip-item";
        item.append(pill(label, group), Object.assign(document.createElement("b"), { textContent: "×" + count }));
        strip.appendChild(item);
    });
    container.prepend(strip);
}

function makeTable(containerId, columns, rows) {
    const container = document.getElementById(containerId);
    if (!container) return;
    container.replaceChildren();
    if (!rows || !rows.length) return;
    const table = document.createElement("table");
    table.className = "data-table";
    const thead = document.createElement("thead");
    const headerRow = document.createElement("tr");
    columns.forEach(column => {
        const th = document.createElement("th");
        th.textContent = column.label;
        headerRow.appendChild(th);
    });
    thead.appendChild(headerRow);
    table.appendChild(thead);
    const tbody = document.createElement("tbody");
    rows.forEach(row => {
        const tr = document.createElement("tr");
        columns.forEach(column => {
            const td = document.createElement("td");
            const value = row[column.key] ?? "—";
            if (column.render) td.appendChild(column.render(value, row)); else td.textContent = value;
            tr.appendChild(td);
        });
        tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    container.appendChild(table);
}

// ---- AST visualisation -------------------------------------------------
const AST_CATEGORIES = [
    ["group",   "▤", /^(body|condition|else|elsebody|ifbody|loopbody|finally|handlers|arguments|args|params|parameters|members|test|then|compoundstmt|block|blockstmt)$/],
    ["jump",    "↩", /^(return|break|continue|raise|yield|throw|goto)/],
    ["decl",    "ƒ", /^(functiondef|asyncfunctiondef|classdef|function|method|class|constructor|variable|declare|param|import|importfrom|compilationunit|program|module|translationunit|interface|enum|package)|decl$/],
    ["control", "⑂", /^(if|while|for|do|try|with|switch|match|catch)(stmt|statement|loop)?$|^(enhancedfor|foreach|dowhile|ifexp|conditionalexpr)/],
    ["assign",  "=", /^(assign|augassign|annassign|assignment|compoundassign)/],
    ["call",    "()", /^(call|methodinvocation|callexpr|new|invocation)/],
    ["operator","⊕", /^(binop|unaryop|boolop|compare|operator|unary|binary|ternary|conditional)|operator$|expr$/],
    ["literal", "#", /^(constant|number|string|list|tuple|dict|set|integer|float|char|bool|true|false|none|null)|literal$/],
    ["name",    "x", /^(name|identifier|attribute|arg|subscript|declref|member|ident|fieldaccess|memberselect)/],
];

function classifyAstNode(kindText, node) {
    if (node && node.kind === "error") return ["error", "✖"];
    if (node && node.kind === "group") return ["group", "▤"];
    const k = String(kindText || "").toLowerCase().replace(/[_\s]/g, "");
    for (const [cat, glyph, rx] of AST_CATEGORIES) if (rx.test(k)) return [cat, glyph];
    return ["stmt", "◦"];
}

function renderASTTree(tree, opts = {}) {
    const stepMode = !!opts.step; const stepNodes = [];
    const container = document.getElementById("astTree");
    if (!container) return;
    container.replaceChildren();
    if (!tree) { container.textContent = "AST visualization is not available."; return; }

    const root = document.createElement("ul"); root.className = "ast-d-root";
    const details = document.getElementById("astNodeDetails");
    const lists = []; let count = 0, maxDepth = 0, selected = null;
    const MAX_NODES = 1800;

    function countDescendants(node) {
        const kids = Array.isArray(node.children) ? node.children : [];
        return kids.reduce((n, k) => n + 1 + countDescendants(k), 0);
    }
    const totalNodes = Math.min(countDescendants(tree) + 1, MAX_NODES);
    // Small trees open completely; large trees open 4 levels so the first view stays readable.
    const openDepth = (stepMode || totalNodes <= 70) ? 99 : 3;

    function showDetails(node, fullName, cat, path) {
        if (!details) return;
        details.replaceChildren();
        const crumbs = document.createElement("div"); crumbs.className = "ast-crumbs";
        path.forEach((part, i) => {
            const c = document.createElement("span"); c.textContent = part; crumbs.appendChild(c);
            if (i < path.length - 1) { const sep = document.createElement("i"); sep.textContent = "›"; crumbs.appendChild(sep); }
        });
        const title = document.createElement("strong"); title.textContent = fullName;
        const chips = document.createElement("div"); chips.className = "ast-chips";
        [["Type", cat], ["Line", node.line ?? "—"], ["Column", node.column ?? "—"],
         ["Children", (node.children || []).length], ["Descendants", countDescendants(node)]].forEach(([k, v]) => {
            const chip = document.createElement("span"); chip.className = "ast-chip";
            chip.innerHTML = ""; const kk = document.createElement("b"); kk.textContent = k; chip.append(kk, " " + v); chips.appendChild(chip);
        });
        details.append(crumbs, title, chips);
        if (node.detail) { const pre = document.createElement("pre"); pre.textContent = node.detail; details.appendChild(pre); }
    }

    function addNode(node, parent, depth, path, parentRec) {
        if (depth > 45 || !node || count >= MAX_NODES) return;
        count++; maxDepth = Math.max(maxDepth, depth);
        const item = document.createElement("li");
        const rec = { item, parent, parentRec: parentRec || null, node, depth, childList: null, box: null };
        stepNodes.push(rec);                                   // pre-order: the order in which the parser builds the tree
        const fullName = String(node.name || node.type || node.label || "Node");
        const split = fullName.indexOf(": ");
        const kindText = split > 0 ? fullName.slice(0, split) : fullName;
        const valueText = (node.kind === "error") ? String(node.detail || "") : (split > 0 ? fullName.slice(split + 2) : "");
        const [cat, glyph] = classifyAstNode(kindText, node);
        const children = Array.isArray(node.children) ? node.children : [];

        const box = document.createElement("button"); box.type = "button";
        box.className = "ast-d-node"; box.dataset.cat = cat;
        const g = document.createElement("span"); g.className = "ast-d-glyph"; g.textContent = glyph; g.setAttribute("aria-hidden", "true");
        const text = document.createElement("span"); text.className = "ast-d-text";
        const kindEl = document.createElement("span"); kindEl.className = "ast-d-kind"; kindEl.textContent = kindText; text.appendChild(kindEl);
        if (valueText) { const v = document.createElement("span"); v.className = "ast-d-value"; v.textContent = valueText.length > 36 ? valueText.slice(0, 35) + "…" : valueText; text.appendChild(v); }
        box.append(g, text); rec.box = box;
        if (node.line) { const m = document.createElement("span"); m.className = "ast-d-meta"; m.textContent = `L${node.line}`; box.appendChild(m); }
        box.title = node.detail || fullName;
        item.appendChild(box);

        let childList = null;
        if (children.length) {
            childList = document.createElement("ul"); childList.className = "ast-d-children";
            const badge = document.createElement("span"); badge.className = "ast-d-badge"; badge.textContent = `+${countDescendants(node)}`; box.appendChild(badge);
            if (depth >= openDepth) { childList.classList.add("ast-collapsed"); item.classList.add("ast-d-closed"); }
            else box.classList.add("ast-expanded");
            lists.push({ childList, box, item }); rec.childList = childList;
            children.forEach(child => addNode(child, childList, depth + 1, path.concat(kindText), rec));
            if (!stepMode) item.appendChild(childList);
        } else { box.classList.add("ast-leaf"); }

        box.addEventListener("click", () => {
            if (childList) {
                const nowHidden = childList.classList.toggle("ast-collapsed");
                item.classList.toggle("ast-d-closed", nowHidden);
                box.classList.toggle("ast-expanded", !nowHidden);
            }
            if (selected) selected.classList.remove("ast-selected");
            selected = box; box.classList.add("ast-selected");
            showDetails(node, fullName, cat, path.concat(kindText));
        });
        if (!stepMode) parent.appendChild(item);
    }
    addNode(tree, root, 0, [], null);

    const canvas = document.createElement("div"); canvas.className = "ast-d-canvas"; canvas.appendChild(root);
    const sizer = document.createElement("div"); sizer.className = "ast-d-sizer"; sizer.appendChild(canvas);
    container.appendChild(sizer);

    // Zoom / fit / fullscreen
    let zoom = 1;
    const resize = () => { sizer.style.width = Math.ceil(canvas.offsetWidth * zoom) + "px"; sizer.style.height = Math.ceil(canvas.offsetHeight * zoom) + "px"; };
    const applyZoom = z => { zoom = Math.min(1.6, Math.max(0.3, z)); canvas.style.transform = `scale(${zoom})`; resize(); const l = document.getElementById("astZoomLevel"); if (l) l.textContent = Math.round(zoom * 100) + "%"; };
    if (window.ResizeObserver) new ResizeObserver(resize).observe(canvas);
    const fit = (floor = 0.3) => { const need = canvas.offsetWidth, have = container.clientWidth - 40; applyZoom(Math.max(floor, need > have ? have / need : 1)); const rootBox = root.querySelector(".ast-d-node");
        if (rootBox) { const r = rootBox.getBoundingClientRect(), c = container.getBoundingClientRect(); container.scrollTo({ left: Math.max(0, container.scrollLeft + (r.left + r.width / 2) - (c.left + c.width / 2)), top: 0, behavior: "instant" }); }
        else container.scrollTo({ left: 0, top: 0, behavior: "instant" }); };
    const wrapper = container.closest(".ast-visual-container");
    const bind = (id, fn) => { const el = document.getElementById(id); if (el) el.onclick = fn; };
    bind("astZoomIn", () => applyZoom(zoom + 0.1));
    bind("astZoomOut", () => applyZoom(zoom - 0.1));
    bind("astFit", () => fit(0.3));
    bind("astFullscreen", () => {
        if (!wrapper) return;
        const on = wrapper.classList.toggle("ast-fullscreen");
        document.body.classList.toggle("ast-noscroll", on);
        const btn = document.getElementById("astFullscreen"); if (btn) btn.textContent = on ? "✕ Close" : "⛶ Fullscreen";
        setTimeout(() => fit(0.6), 50);
    });
    container.addEventListener("wheel", e => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); applyZoom(zoom + (e.deltaY < 0 ? 0.1 : -0.1)); } }, { passive: false });
    // Initial view: fit the tree, but never smaller than 70% so labels stay readable (pan or use Fullscreen for wide trees).
    requestAnimationFrame(() => fit(0.7));

    // Drag-to-pan
    container.onpointerdown = e => { if (e.target.closest(".ast-d-node")) return; window.__astDrag = { x: e.clientX, y: e.clientY, l: container.scrollLeft, t: container.scrollTop }; container.classList.add("ast-panning"); };
    if (!window.__astPanBound) {
        window.__astPanBound = true;
        window.addEventListener("pointermove", e => { const c = document.getElementById("astTree"); const d = window.__astDrag; if (!d || !c) return; c.scrollLeft = d.l - (e.clientX - d.x); c.scrollTop = d.t - (e.clientY - d.y); });
        window.addEventListener("pointerup", () => { window.__astDrag = null; const c = document.getElementById("astTree"); if (c) c.classList.remove("ast-panning"); });
        window.addEventListener("keydown", e => { if (e.key === "Escape") { const w = document.querySelector(".ast-visual-container.ast-fullscreen"); if (w) document.getElementById("astFullscreen").click(); } });
    }

    const countEl = document.getElementById("astNodeCount"); if (countEl) countEl.textContent = `${count} NODES · DEPTH ${maxDepth + 1}`;
    bind("astExpandAll", () => { lists.forEach(x => { x.childList.classList.remove("ast-collapsed"); x.item.classList.remove("ast-d-closed"); x.box.classList.add("ast-expanded"); }); setTimeout(() => fit(0.6), 30); });
    bind("astCollapseAll", () => lists.forEach((x, i) => { if (i === 0) return; x.childList.classList.add("ast-collapsed"); x.item.classList.add("ast-d-closed"); x.box.classList.remove("ast-expanded"); }));
    // ---- step-by-step controller: nodes are mounted one at a time in parser (pre-order) order ----
    let pos = 0, currentBox = null;
    const reveal = rec => {
        rec.parent.appendChild(rec.item);
        if (rec.parentRec && !rec.parentRec.item.contains(rec.parent)) rec.parentRec.item.appendChild(rec.parent);
    };
    const hide = rec => {
        rec.item.remove();
        if (rec.parentRec && rec.parent.children.length === 0) rec.parent.remove();
    };
    const controller = {
        total: stepNodes.length, nodes: stepNodes, stepMode,
        get pos() { return pos; },
        goTo(n) {
            n = Math.max(0, Math.min(stepNodes.length, n));
            while (pos < n) { reveal(stepNodes[pos]); pos++; }
            while (pos > n) { pos--; hide(stepNodes[pos]); }
            if (currentBox) currentBox.classList.remove("ast-step-current");
            const cur = pos > 0 ? stepNodes[pos - 1] : null;
            currentBox = cur ? cur.box : null;
            if (currentBox) {
                currentBox.classList.add("ast-step-current");
                requestAnimationFrame(() => {
                    const r = currentBox.getBoundingClientRect(), c = container.getBoundingClientRect();
                    container.scrollTo({ left: Math.max(0, container.scrollLeft + (r.left + r.width / 2) - (c.left + c.width / 2)),
                                         top: Math.max(0, container.scrollTop + (r.top + r.height / 2) - (c.top + c.height / 2)), behavior: "smooth" });
                });
            }
            return cur;
        }
    };
    if (stepMode && countEl) countEl.textContent = `${count} NODES · DEPTH ${maxDepth + 1}`;
    if (details) { details.textContent = "Click a node to inspect it — its path from the root, type, line and size are shown here. Click a node with a +N badge to expand or collapse its branch."; }
    return controller;
}

function putInDetails(preId, summaryText, title) {
    const pre = document.getElementById(preId);
    if (!pre) return;
    let details = pre.closest("details.technical-details");
    if (!details) {
        details = document.createElement("details");
        details.className = "technical-details";
        pre.parentNode.insertBefore(details, pre);
        details.appendChild(pre);
    }
    details.replaceChildren();
    const summary = document.createElement("summary");
    summary.textContent = title || "View technical details";
    const note = document.createElement("p");
    note.className = "feature-note";
    note.textContent = summaryText;
    details.append(summary, note, pre);
}


function renderCrossLanguage(data) {
    const host = document.getElementById("crossLanguageOutput");
    if (!host) return;
    host.replaceChildren();
    const translations = (data && data.translations) || {};
    ["python", "c", "cpp", "java", "javascript"].forEach(language => {
        const item = translations[language] || {};
        const card = document.createElement("details");
        card.className = "translation-card";
        card.open = language === (data.source_language || "");
        const summary = document.createElement("summary");
        const name = document.createElement("strong");
        name.textContent = language === "cpp" ? "C++" : language === "javascript" ? "JavaScript" : language.toUpperCase();
        const statusBadge = document.createElement("span");
        statusBadge.className = "translation-status " + (item.status || "unsupported");
        statusBadge.textContent = (item.status || "unsupported").toUpperCase();
        summary.append(name, statusBadge);
        const pre = document.createElement("pre");
        pre.textContent = item.code || "No supported statements could be translated.";
        card.append(summary, pre);
        if (item.issues && item.issues.length) {
            const issues = document.createElement("ul");
            issues.className = "translation-issues";
            item.issues.forEach(issue => {
                const li = document.createElement("li");
                li.textContent = `Line ${issue.line || "?"}: ${issue.message}`;
                issues.appendChild(li);
            });
            card.appendChild(issues);
        }
        const note = document.createElement("p");
        note.className = "feature-note";
        note.textContent = `${item.translated_statements || 0} statement(s) translated. ${item.note || ""}`;
        card.appendChild(note);
        host.appendChild(card);
    });
    const note = document.createElement("p");
    note.className = "feature-note";
    note.textContent = "Translation supports scalar declarations, assignments, basic expressions and print statements. Loops, functions, arrays, classes and other unsupported constructs are reported rather than guessed.";
    host.prepend(note);
}

function displayResults(result) {
    renderCrossLanguage(result.cross_language);
    const summary = result.summary || {};
    const tokens = result.tokens || [];
    document.getElementById("tokensOutput").textContent = `${tokens.length} tokens were identified. See the compact table below; full token data is available in the downloaded report.`;
    document.getElementById("astOutput").textContent = "The syntax is valid. Explore the visual AST tree below; the full JSON representation is hidden in technical details.";
    document.getElementById("symbolOutput").textContent = `${summary.symbol_count ?? 0} names were identified. This is a declaration index, not a complete type checker.`;
    document.getElementById("tacOutput").textContent = (result.tac || []).join("\n");
    document.getElementById("optimizedOutput").textContent = (result.optimized_tac || []).join("\n");
    // Target output has two valid shapes: an instruction array (Python VM)
    // or a metadata object containing an instructions array (C/C++ VM and
    // native toolchains). Normalize both before rendering the technical panel.
    const targetOutput = result.target_code || [];
    const targetInstructions = Array.isArray(targetOutput)
        ? targetOutput
        : (Array.isArray(targetOutput.instructions) ? targetOutput.instructions : []);
    document.getElementById("targetCodeOutput").textContent = targetInstructions.join("\n");

    // Token-type legend strip with counts
    const tokenTypes = {};
    tokens.forEach(t => { tokenTypes[t.type] = (tokenTypes[t.type] || 0) + 1; });
    makeTable("tokenTableOutput", TOKEN_COLUMNS, tokens.slice(0, 40));
    addStripBefore("tokenTableOutput", Object.entries(tokenTypes).sort((a, b) => b[1] - a[1]).map(([k, v]) => [k, v, "tok"]));
    if (tokens.length > 40) {
        const note = document.createElement("p"); note.className = "feature-note";
        note.textContent = `Showing first 40 of ${tokens.length} tokens to keep the report readable.`;
        document.getElementById("tokenTableOutput").appendChild(note);
    }

    const symbols = Object.entries(result.symbol_table || {}).map(([name, info]) => ({
        name, type: info.type || info.kind, declared: info.declared_type || "—",
        initialized: info.initialized === undefined ? "—" : (info.initialized ? "Yes" : "No"),
        line: info.line, scope: info.scope
    }));
    makeTable("symbolTableOutput", [
        { key: "name", label: "Name", render: v => codeChip(v) },
        { key: "type", label: "Kind", render: v => pill(v, "sym") },
        { key: "declared", label: "Type", render: v => v === "—" ? numBadge("—") : codeChip(v) },
        { key: "initialized", label: "Initialized", render: v => yesNo(v) },
        { key: "line", label: "Line", render: v => numBadge(v) },
        { key: "scope", label: "Scope", render: v => { const c = document.createElement("span"); c.className = "cell-scope"; c.textContent = v ?? "—"; return c; } }
    ], symbols);
    const symKinds = {};
    symbols.forEach(sy => { symKinds[sy.type] = (symKinds[sy.type] || 0) + 1; });
    addStripBefore("symbolTableOutput", Object.entries(symKinds).sort((a, b) => b[1] - a[1]).map(([k, v]) => [k, v, "sym"]));

    renderASTTree(result.ast_tree);
    putInDetails("astOutput", "Raw parser structure is for debugging; the tree above is the readable view.", "View raw AST data");
    putInDetails("tacOutput", "Intermediate instructions before optimization.", "View intermediate instructions");
    putInDetails("optimizedOutput", "Instructions after the optimizations listed below.", "View optimized instructions");
    putInDetails("symbolOutput", "The complete symbol dictionary is intended for debugging.", "View raw symbol data");
    putInDetails("targetCodeOutput", "Target code is only shown when a supported backend exists.", "View target-code details");
    placeCodeView("tacOutput", result.tac || [], null, "tacView");
    placeCodeView("optimizedOutput", result.optimized_tac || [], result.tac || [], "optimizedView");
    placeCodeView("targetCodeOutput", targetInstructions, null, "targetView");
    renderOptimizationBar(result);

    const values = {
        summaryTokens: summary.token_count,
        summaryStatements: summary.statement_count,
        summarySymbols: summary.symbol_count,
        summaryInstructions: summary.optimized_count
    };
    Object.entries(values).forEach(([id, value]) => {
        const el = document.getElementById(id);
        if (el) el.textContent = value ?? 0;
    });

    const report = result.optimization_report || {};
    const reportContainer = document.getElementById("optimizationReportOutput");
    if (reportContainer) {
        reportContainer.replaceChildren();
        const labels = [
            ["constant_folding", "Constant folding"],
            ["constant_propagation", "Constant propagation"],
            ["dead_code_elimination", "Dead assignments removed"],
            ["branch_folding", "Branches folded"], ["unreachable_code", "Unreachable removed"],
            ["instructions_before", "Before"], ["instructions_after", "After"]
        ];
        labels.forEach(([key, label]) => {
            const chip = document.createElement("span"); chip.className = "optimization-chip";
            chip.textContent = `${label}: ${report[key] ?? 0}`; reportContainer.appendChild(chip);
        });
        const explanation = document.createElement("p"); explanation.className = "feature-note";
        explanation.textContent = report.note || ""; reportContainer.appendChild(explanation);
    }
}

function renderOptimizationBar(result) {
    const host = document.getElementById("optimizedView"); if (!host) return;
    const before = (result.tac || []).length, after = (result.optimized_tac || []).length;
    const bar = document.createElement("div"); bar.className = "opt-bar";
    const pct = before ? Math.round((before - after) / before * 100) : 0;
    bar.innerHTML = "";
    const text = document.createElement("span");
    text.textContent = `${before} → ${after} instructions` + (before > after ? ` · ${before - after} removed (${pct}% smaller)` : " · no reduction on this program");
    const track = document.createElement("span"); track.className = "opt-track";
    const fill = document.createElement("i"); fill.style.width = (before ? Math.max(4, after / before * 100) : 100) + "%"; track.appendChild(fill);
    bar.append(text, track);
    host.parentNode.insertBefore(bar, host);
}

function resetPipeline() {
    compilationStages = [];
    pipelineStages.forEach(stage => {
        stage.classList.remove("active-stage", "completed-stage");
        const label = stage.querySelector(".stage-status");
        if (label) label.textContent = "Waiting";
    });
    pipelineStageTitle.textContent = "Select a Pipeline Stage";
    pipelineStageDescription.textContent = "Compile your code first, then select a stage to inspect its real output.";
    pipelineStageOutput.textContent = "No stage output available yet.";
    pipelineStageBadge.textContent = "WAITING";
    pipelineStageBadge.className = "pipeline-waiting";
}

function formatStageOutput(output) {
    return typeof output === "string" ? output : JSON.stringify(output, null, 2);
}

function addStageHeading(container, text) {
    const heading = document.createElement("h4");
    heading.className = "stage-result-heading";
    heading.textContent = text;
    container.appendChild(heading);
}

function addStageNote(container, text) {
    const note = document.createElement("p");
    note.className = "stage-result-note";
    note.textContent = text;
    container.appendChild(note);
}

function addStageList(container, items, className = "stage-result-list") {
    const list = document.createElement("ul");
    list.className = className;
    items.forEach(item => {
        const li = document.createElement("li");
        li.textContent = item;
        list.appendChild(li);
    });
    container.appendChild(list);
}


function addStageJsonPanel(container, title, value) {
    if (!value) return;
    addStageHeading(container, title);
    const pre = document.createElement("pre");
    pre.className = "stage-json-tree";
    pre.textContent = JSON.stringify(value, null, 2);
    container.appendChild(pre);
}

const STAGE_RENDERERS = {
    value: v => codeChip(v), name: v => codeChip(v),
    type: v => pill(v, "tok"), line: v => numBadge(v), column: v => numBadge(v), count: v => numBadge(v),
    kind: v => pill(v, "sym"), scope: v => { const c = document.createElement("span"); c.className = "cell-scope"; c.textContent = v ?? "—"; return c; }
};

function addStageTable(container, columns, rows, limit = 12) {
    columns = columns.map(c => c.render ? c : Object.assign({}, c, { render: STAGE_RENDERERS[c.key] }));
    if (!rows || !rows.length) {
        addStageNote(container, "No items were produced in this stage.");
        return;
    }
    const wrap = document.createElement("div");
    wrap.className = "stage-table-wrap";
    const table = document.createElement("table");
    table.className = "stage-result-table";
    const head = document.createElement("tr");
    columns.forEach(column => {
        const th = document.createElement("th"); th.textContent = column.label; head.appendChild(th);
    });
    const thead = document.createElement("thead"); thead.appendChild(head); table.appendChild(thead);
    const tbody = document.createElement("tbody");
    rows.slice(0, limit).forEach(row => {
        const tr = document.createElement("tr");
        columns.forEach(column => {
            const td = document.createElement("td"); const v = row[column.key] ?? "—";
            if (column.render) td.appendChild(column.render(v, row)); else td.textContent = v; tr.appendChild(td);
        });
        tbody.appendChild(tr);
    });
    table.appendChild(tbody); wrap.appendChild(table); container.appendChild(wrap);
    if (rows.length > limit) addStageNote(container, `Showing ${limit} of ${rows.length}. Open technical output for the complete data.`);
}

function addCodePanel(container, title, lines, compareWith) {
    const panel = document.createElement("section"); panel.className = "stage-code-panel";
    addStageHeading(panel, title);
    panel.appendChild(buildCodeView(lines || [], compareWith)); container.appendChild(panel);
}

function countAstKinds(root) {
    const counts = {};
    function visit(node) {
        if (!node || typeof node !== "object") return;
        const kind = node.name || node.type || node.node_type;
        if (kind) counts[kind] = (counts[kind] || 0) + 1;
        (node.children || []).forEach(visit);
    }
    visit(root);
    return counts;
}

function renderStageResult(container, stage, index, result) {
    const summary = document.createElement("div");
    summary.className = "stage-human-summary";
    summary.textContent = stage.summary || stage.description || "Stage completed.";
    container.appendChild(summary);

    if (stage.status === "skipped") {
        addStageNote(container, "This stage was not executed because an earlier stage failed. Fix the reported error and compile again.");
        return;
    }
    if (stage.status === "error") {
        Viz.renderStageError(container, stage, result);
        if (index === 1 && result.ast_tree) addStageNote(container, "The tree above the error node is everything the parser managed to build before it stopped (see the animated AST).");
        return;
    }
    if (index === 4 && result.source_view) { Viz.renderOptimizationSummaryInStage(container, result); }
    if (index === 0) {
        addStageJsonPanel(container, "Lexical token structure (token tree)", result.lexical_tree);
        const tokens = result.tokens || [];
        addStageHeading(container, "Recognized tokens");
        addStageTable(container, [
            { key: "value", label: "Code" }, { key: "type", label: "Token type" },
            { key: "line", label: "Line" }, { key: "column", label: "Column" }
        ], tokens, 12);
    } else if (index === 1) {
        const counts = countAstKinds(result.ast_tree);
        const entries = Object.entries(counts).sort((a,b) => b[1]-a[1]);
        addStageHeading(container, "What the parser found");
        addStageTable(container, [{key:"kind",label:"Syntax element"},{key:"count",label:"Count"}],
            entries.map(([kind,count])=>({kind,count})), 10);
        addStageJsonPanel(container, "Parsed Abstract Syntax Tree", result.ast_tree);
        addStageNote(container, "The syntax tree represents the structure of your program. Expand the AST section below if you want to inspect its branches.");
    } else if (index === 2) {
        const symbols = Object.entries(result.symbol_table || {}).map(([name, info]) => ({
            name, kind: info.kind || info.type || "name", line: info.line ?? "—", scope: info.scope || "—"
        }));
        addStageHeading(container, "Names found in your program");
        addStageTable(container, [{key:"name",label:"Name"},{key:"kind",label:"Kind"},{key:"line",label:"Line"},{key:"scope",label:"Scope"}], symbols, 15);
        addStageJsonPanel(container, "Semantic AST with symbol and diagnostic summary", result.semantic_ast);
        const report = result.semantic_report || {};
        const issues = report.issues || [];
        addStageNote(container, `Semantic checks completed: ${(report.checks || []).join(", ")}.`);
        if (issues.length) {
            addStageHeading(container, "Potential semantic issues");
            addStageList(container, issues.map(x => `Line ${x.line || "?"}: ${x.message}`));
        } else {
            addStageNote(container, "No semantic warnings were found by the checks supported for this language.");
        }
    } else if (index === 3) {
        const instructions = result.tac || [];
        addStageHeading(container, `Intermediate instructions (${instructions.length})`);
        addCodePanel(container, "Generated intermediate code", instructions);
        addStageNote(container, "These are educational intermediate instructions, not processor machine code.");
        if (result.loops && result.loops.total) {
            const l = result.loops;
            addStageNote(container, `Loops found: ${l.for} for, ${l.while} while, ${l.do_while} do-while. Each loop becomes a label, a conditional jump out of the loop, and a GOTO back to the label.`);
        }
    } else if (index === 4) {
        const report = result.optimization_report || {};
        const metrics = [
            ["Constant folding", report.constant_folding ?? 0],
            ["Constant propagation", report.constant_propagation ?? 0],
            ["Dead assignments removed", report.dead_code_elimination ?? 0],
            ["Branches folded", report.branch_folding ?? 0],
            ["Unreachable code removed", report.unreachable_code ?? 0],
            ["Jumps / labels cleaned", report.control_flow_cleanup ?? 0],
            ["Instructions before", report.instructions_before ?? (result.tac || []).length],
            ["Instructions after", report.instructions_after ?? (result.optimized_tac || []).length],
            ["Instructions removed", report.instructions_removed ?? 0]
        ];
        addStageHeading(container, "Optimization report");
        const metricGrid = document.createElement("div"); metricGrid.className = "stage-metric-grid";
        metrics.forEach(([label,value]) => {
            const item = document.createElement("div"); item.className = "stage-metric";
            const number = document.createElement("strong"); number.textContent = String(value);
            const caption = document.createElement("span"); caption.textContent = label;
            item.append(number, caption); metricGrid.appendChild(item);
        });
        container.appendChild(metricGrid);
        addStageNote(container, report.note || "Optimization details are shown below.");
        addCodePanel(container, "Before optimization", result.tac || []);
        addCodePanel(container, "After optimization (changed lines highlighted)", result.optimized_tac || [], result.tac || []);
        addStageJsonPanel(container, "AST before optimization", result.ast_tree);
        addStageJsonPanel(container, "AST after optimization", result.optimized_ast_tree);
        const changed = (result.tac || []).length - (result.optimized_tac || []).length;
        addStageNote(container, changed > 0
            ? `Result: ${changed} intermediate instruction(s) removed. Compare the two versions above to see the changes.`
            : "Result: instruction count did not decrease in this run. The report above shows which optimization rules were applied.");
    } else if (index === 5) {
        addStageHeading(container, "Generated target instructions");
        const target = result.target_code || stage.output;
        if (target && !Array.isArray(target) && Array.isArray(target.instructions)) {
            addStageNote(container, `${target.kind || "Target output"} · Backend: ${target.backend || "PolyCompile"}`);
            addCodePanel(container, "Target code", target.instructions);
            addStageNote(container, target.summary || stage.summary || "Target output generated.");
            if (typeof target.simulated_output === "string") {
                addStageHeading(container, "Simulated output (PolyCompile VM)");
                const sim = target.simulation || {};
                addCodePanel(container, "Program output", (target.simulated_output || "(no output)").replace(/\n$/, "").split("\n"));
                addStageNote(container, sim.error
                    ? `Simulation stopped: ${sim.error}.`
                    : `Executed ${sim.steps} intermediate instruction(s); exit code ${sim.exit_code}. Use "Run Program" to run it with the real compiler.`);
            }
        } else if (Array.isArray(target)) {
            addCodePanel(container, "Educational stack-machine code", target);
            addStageNote(container, stage.summary || "Target output generated.");
        } else {
            addStageNote(container, stage.summary || "Target code was not generated.");
        }
    }

    const details = document.createElement("details");
    details.className = "technical-details stage-technical-details";
    const label = document.createElement("summary"); label.textContent = "Show raw technical data";
    const pre = document.createElement("pre"); pre.textContent = formatStageOutput(stage.output);
    details.append(label, pre); container.appendChild(details);
}

function showPipelineStage(index) {
    if (!compilationStages.length) {
        pipelineStageTitle.textContent = "Compilation Required";
        pipelineStageDescription.textContent = "Compile your source code before inspecting stages.";
        pipelineStageOutput.textContent = "No compilation output available.";
        return;
    }
    const stage = compilationStages[index];
    if (!stage) return;
    pipelineStages.forEach((button, i) => button.classList.toggle("active-stage", i === index));
    pipelineStageTitle.textContent = stage.name;
    pipelineStageDescription.textContent = stage.description;
    pipelineStageOutput.replaceChildren();
    renderStageResult(pipelineStageOutput, stage, index, latestCompilation?.result || {});
    pipelineStageBadge.textContent = stage.status === "skipped" ? "NOT EXECUTED" : stage.status.toUpperCase();
    pipelineStageBadge.className = stage.status === "success" ? "pipeline-success" : (stage.status === "partial" ? "pipeline-partial" : (stage.status === "error" ? "pipeline-error" : "pipeline-waiting"));
}

pipelineStages.forEach(button => button.addEventListener("click", () => showPipelineStage(Number(button.dataset.stage))));

function paintPipelineStage(button, stage) {
    button.classList.remove("active-stage", "completed-stage", "error-stage", "skipped-stage", "running-stage");
    const label = button.querySelector(".stage-status");
    if (!stage) { if (label) label.textContent = "Waiting"; return; }
    if (stage.status === "success") { button.classList.add("completed-stage"); if (label) label.textContent = "✓ Completed"; }
    else if (stage.status === "partial") { button.classList.add("completed-stage"); if (label) label.textContent = "! Partial"; }
    else if (stage.status === "error") { button.classList.add("error-stage"); if (label) label.textContent = "✖ Error"; }
    else if (stage.status === "skipped") { button.classList.add("skipped-stage"); if (label) label.textContent = "⏸ Not executed"; }
    else if (label) label.textContent = "Waiting";
}

let pipelineAnimTimer = null;
function updatePipeline(stages, options = {}) {
    compilationStages = stages || [];
    clearTimeout(pipelineAnimTimer);
    const failedIndex = compilationStages.findIndex(s => s.status === "error");
    const showAfter = () => {
        pipelineStages.forEach((button, index) => paintPipelineStage(button, compilationStages[index]));
        if (compilationStages.length) showPipelineStage(failedIndex >= 0 ? failedIndex : 0);
    };
    if (!options.animate || !compilationStages.length) { showAfter(); return; }
    // Run the stages one after another so the person can watch where the compiler stops.
    pipelineStages.forEach(button => paintPipelineStage(button, null));
    let i = 0;
    const tick = () => {
        if (i >= pipelineStages.length) { showAfter(); return; }
        const stage = compilationStages[i];
        pipelineStages[i].classList.add("running-stage");
        const label = pipelineStages[i].querySelector(".stage-status"); if (label) label.textContent = "Running…";
        pipelineAnimTimer = setTimeout(() => {
            paintPipelineStage(pipelineStages[i], stage);
            if (stage && stage.status === "error") {
                for (let j = i + 1; j < pipelineStages.length; j++) paintPipelineStage(pipelineStages[j], compilationStages[j]);
                showAfter(); return;
            }
            i++; tick();
        }, 260);
    };
    tick();
}

compileButton.addEventListener("click", async () => {
    const language = languageSelect.value;
    const code = codeEditor.value;
    if (!code.trim()) {
        status.textContent = "Please enter some code first.";
        codeEditor.focus();
        return;
    }
    resetPipeline();
    resetResults();
    Viz.reset();
    status.textContent = "Compiling through six compiler stages...";
    compileButton.disabled = true;
    compileButton.textContent = "Compiling...";
    try {
        const response = await fetch("/compile", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ language, code })
        });
        const data = await response.json();
        if (!response.ok || !data.success) throw new Error(data.error || "Compilation failed.");
        const result = data.result;
        latestCompilation = { language, code, result, compiledAt: new Date().toISOString() };
        if (result.status === "error") {
            // The compiler stopped at one stage: show exactly where, what was built before it, and skip the rest.
            Viz.showFailure(result);
            updatePipeline(result.stages, { animate: true });
            const e = result.error;
            status.textContent = `✖ ${e.kind} at stage ${e.stage_index + 1} (${e.stage_name})` + (e.line ? `, line ${e.line}` : "") + " — later stages were not executed.";
        } else {
            displayResults(result);
            Viz.showSuccess(result);
            updatePipeline(result.stages, { animate: true });
            status.textContent = "✓ All six stages completed. Watch the AST being built, and see what the optimizer changed.";
        }
    } catch (error) {
        latestCompilation = null;
        status.textContent = "Compilation Error: " + error.message;
        const ast = document.getElementById("astTree");
        if (ast) ast.textContent = "AST unavailable because compilation did not complete.";
    } finally {
        compileButton.disabled = false;
        compileButton.innerHTML = "<span>⌘</span> Analyze Stages";
    }
});

if (runCodeButton) runCodeButton.addEventListener("click", async () => {
    const language = languageSelect.value;
    const code = codeEditor.value;
    const output = document.getElementById("executionOutput");
    const runtimeStatus = document.getElementById("runtimeStatus");
    if (!code.trim()) { status.textContent = "Please enter code before running."; codeEditor.focus(); return; }
    runCodeButton.disabled = true;
    runCodeButton.textContent = "Running…";
    output.textContent = "Starting the selected language runtime…";
    status.textContent = "Executing with the installed language toolchain…";
    try {
        const response = await fetch("/run", { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ language, code, stdin: document.getElementById("programInput").value }) });
        const data = await response.json();
        const sections = [];
        if (data.stdout) sections.push("STDOUT\n" + data.stdout);
        if (data.stderr) sections.push((data.phase === "compile" ? "COMPILER DIAGNOSTICS" : "STDERR") + "\n" + data.stderr);
        if (!sections.length) sections.push(data.success ? "Program completed with no output." : (data.message || "Execution failed."));
        if (data.exit_code !== null && data.exit_code !== undefined) sections.push("Exit code: " + data.exit_code);
        output.textContent = sections.join("\n\n");
        runtimeStatus.textContent = data.message || (data.success ? "Execution successful." : "Execution failed.");
        status.textContent = data.success ? "✓ Program executed successfully." : "Program did not complete successfully.";
    } catch (error) {
        output.textContent = "Runner request failed: " + error.message;
        status.textContent = "Execution service error.";
    } finally {
        runCodeButton.disabled = false;
        runCodeButton.innerHTML = "<span>▶</span> Run Program";
    }
});

async function refreshRuntimeStatus() {
    const el = document.getElementById("runtimeStatus");
    if (!el) return;
    try {
        const response = await fetch("/runtimes");
        const data = await response.json();
        el.textContent = Object.entries(data).map(([lang, info]) => lang.toUpperCase() + ": " + (info.available ? "available" : "not installed")).join(" · ");
    } catch (_) { el.textContent = "Runtime availability could not be checked."; }
}
refreshRuntimeStatus();

if (downloadReportButton) downloadReportButton.addEventListener("click", () => {
    if (!latestCompilation) {
        status.textContent = "Compile a program before downloading its report.";
        return;
    }
    const report = {
        project: "PolyCompile Educational Compiler",
        generated_at: latestCompilation.compiledAt,
        language: latestCompilation.language,
        source_code: latestCompilation.code,
        ...latestCompilation.result
    };
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "polycompile-report.json";
    link.click();
    URL.revokeObjectURL(url);
});

if (runTestsButton) runTestsButton.addEventListener("click", async () => {
    const resultContainer = document.getElementById("testBenchResults");
    runTestsButton.disabled = true;
    runTestsButton.textContent = "Running Tests...";
    resultContainer.textContent = "Running regression test suite...";
    try {
        const response = await fetch("/test-suite");
        const data = await response.json();
        resultContainer.replaceChildren();
        const heading = document.createElement("h4");
        heading.textContent = `${data.passed} / ${data.total} tests passed`;
        heading.className = data.passed === data.total ? "tests-all-pass" : "tests-some-fail";
        resultContainer.appendChild(heading);
        const list = document.createElement("div");
        list.className = "test-case-list";
        data.results.forEach(test => {
            const row = document.createElement("div");
            row.className = "test-case-row";
            const badge = document.createElement("span");
            badge.className = test.passed ? "test-pass" : "test-fail";
            badge.textContent = test.passed ? "PASS" : "FAIL";
            const name = document.createElement("strong");
            name.textContent = test.name;
            const detail = document.createElement("small");
            detail.textContent = test.detail;
            row.append(badge, name, detail);
            list.appendChild(row);
        });
        resultContainer.appendChild(list);
    } catch (error) {
        resultContainer.textContent = "Test bench error: " + error.message;
    } finally {
        runTestsButton.disabled = false;
        runTestsButton.textContent = "Run Test Bench";
    }
});

selectLanguage(languageSelect.value || "python");
resetPipeline();
resetResults();

/* =========================================
   POLYCOMPILE DARK / LIGHT MODE
========================================= */

const themeToggle = document.getElementById("themeToggle");

function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;

    if (theme === "dark") {
        themeToggle.textContent = "☀️";
        themeToggle.title = "Switch to light mode";
        themeToggle.setAttribute("aria-label", "Switch to light mode");
    } else {
        themeToggle.textContent = "🌙";
        themeToggle.title = "Switch to dark mode";
        themeToggle.setAttribute("aria-label", "Switch to dark mode");
    }

    localStorage.setItem("polycompile-theme", theme);
}

if (themeToggle) {
    const savedTheme = localStorage.getItem("polycompile-theme") || "dark";

    applyTheme(savedTheme);

    themeToggle.addEventListener("click", () => {
        const currentTheme = document.documentElement.dataset.theme;
        const newTheme = currentTheme === "dark" ? "light" : "dark";

        applyTheme(newTheme);
    });
}
