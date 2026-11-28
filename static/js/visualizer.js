// ==========================================================================
// POLYCOMPILE - VISUALIZER
//   * stage strip + error banner (where did the compiler stop, and why)
//   * step-by-step AST build (stops at the error node when the syntax is wrong)
//   * optimization lab: source lines before / after, with a step-by-step replay
// Loaded after script.js (uses its helpers: renderASTTree, makeTable, TOKEN_COLUMNS, ...).
// ==========================================================================

const Viz = (() => {
    const $ = id => document.getElementById(id);
    const STAGES = ["Lexical", "Syntax", "Semantic", "Intermediate", "Optimization", "Target"];
    const CARD_PRE_IDS = ["tokensOutput", "astOutput", "symbolOutput", "tacOutput", "optimizedOutput", "targetCodeOutput"];
    let stepper = null, optLab = null, lastResult = null;

    function h(tag, cls, text) {
        const e = document.createElement(tag);
        if (cls) e.className = cls;
        if (text !== undefined && text !== null) e.textContent = text;
        return e;
    }
    const cardOf = i => { const pre = $(CARD_PRE_IDS[i]); return pre ? pre.closest(".result-card") : null; };

    // ------------------------------------------------------------------ cards
    function setCardState(i, status, message) {
        const card = cardOf(i); if (!card) return;
        card.classList.remove("card-error", "card-skipped");
        card.querySelectorAll(":scope > .stage-card-note").forEach(n => n.remove());
        if (status !== "error" && status !== "skipped") return;
        card.classList.add(status === "error" ? "card-error" : "card-skipped");
        const note = h("div", "stage-card-note " + status, (status === "error" ? "✖ " : "⏸ ") + message);
        const heading = card.querySelector(".result-heading");
        heading.after(note);
    }

    function reset() {
        stopPlay();
        if (optLab && optLab.timer) clearTimeout(optLab.timer);
        stepper = null; optLab = null; lastResult = null;
        ["errorBanner", "stageStrip"].forEach(id => { const e = $(id); if (e) { e.hidden = true; e.replaceChildren(); } });
        const lab = $("optimizationLab"); if (lab) lab.replaceChildren();
        for (let i = 0; i < 6; i++) setCardState(i, "ok");
        setErrorLine(null);
        const panel = $("astStepPanel"); if (panel) panel.hidden = true;
    }

    // ------------------------------------------------------------------ editor error marker
    function setErrorLine(line) {
        errorLineMarker = line || null;
        updateLineNumbers();
        const area = document.querySelector(".code-area");
        let overlay = $("errLineOverlay");
        if (!line) { if (overlay) overlay.hidden = true; return; }
        if (!overlay) { overlay = h("div", "err-line-overlay"); overlay.id = "errLineOverlay"; area.appendChild(overlay); }
        overlay.hidden = false;
        const place = () => {
            const cs = getComputedStyle(codeEditor);
            const lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.8;
            overlay.style.height = lh + "px";
            overlay.style.left = lineNumbers.offsetWidth + "px";
            overlay.style.top = (parseFloat(cs.paddingTop) + (line - 1) * lh - codeEditor.scrollTop) + "px";
        };
        place();
        codeEditor.onscroll = () => { lineNumbers.scrollTop = codeEditor.scrollTop; place(); };
        const cs = getComputedStyle(codeEditor), lh = parseFloat(cs.lineHeight) || 23;
        codeEditor.scrollTop = Math.max(0, (line - 4) * lh);
        place();
    }

    function goToLine(line, col) {
        const lines = codeEditor.value.split("\n");
        let start = 0; for (let i = 0; i < line - 1 && i < lines.length; i++) start += lines[i].length + 1;
        const end = start + (lines[line - 1] || "").length;
        codeEditor.focus();
        codeEditor.setSelectionRange(col ? Math.min(end, start + col - 1) : start, end);
        document.getElementById("compiler").scrollIntoView({ behavior: "smooth", block: "start" });
    }

    // ------------------------------------------------------------------ stage strip + banner
    function renderStageStrip(result) {
        const strip = $("stageStrip"); strip.replaceChildren(); strip.hidden = false;
        result.stages.forEach((s, i) => {
            const chip = h("span", "strip-stage s-" + s.status);
            chip.append(h("b", null, String(i + 1)), h("span", null, STAGES[i]),
                h("i", null, s.status === "success" ? "✓" : s.status === "partial" ? "!" : s.status === "error" ? "✖" : "⏸"));
            chip.title = s.summary || s.name;
            strip.appendChild(chip);
            if (i < 5) strip.appendChild(h("span", "strip-arrow", "→"));
        });
        if (result.compile_time_ms !== undefined) strip.appendChild(h("span", "strip-time", `${result.compile_time_ms} ms`));
    }

    function renderErrorBanner(result) {
        const e = result.error, box = $("errorBanner");
        box.replaceChildren(); box.hidden = false;
        const head = h("div", "eb-head");
        head.append(h("span", "eb-icon", "✖"));
        const titles = h("div");
        titles.append(h("h3", null, `${e.kind} — compilation stopped`));
        titles.append(h("p", null, `Stage ${e.stage_index + 1} of 6 · ${e.stage_name}` + (e.line ? ` · Line ${e.line}` + (e.column ? `, Column ${e.column}` : "") : "")));
        head.append(titles); box.append(head);
        box.append(h("div", "eb-message", e.message));
        if (e.snippet) {
            const snip = h("div", "eb-snippet");
            e.snippet.lines.forEach(l => {
                const row = h("div", "eb-line" + (l.error ? " is-error" : ""));
                row.append(h("span", "eb-no", String(l.no)), h("code", null, l.text.replace(/\t/g, "    ") || " "));
                snip.append(row);
                if (l.error && e.column) {
                    const prefix = l.text.slice(0, Math.max(0, e.column - 1)).replace(/\t/g, "    ");
                    const caret = h("div", "eb-line eb-caret");
                    caret.append(h("span", "eb-no", ""), h("code", null, " ".repeat(prefix.length) + "^"));
                    snip.append(caret);
                }
            });
            box.append(snip);
        }
        if (e.hint) box.append(h("div", "eb-hint", "💡 " + e.hint));
        const actions = h("div", "eb-actions");
        if (e.line) {
            const go = h("button", "secondary-button", `Go to line ${e.line}`); go.type = "button";
            go.onclick = () => goToLine(e.line, e.column); actions.append(go);
        }
        if (e.raw && e.raw !== e.message) {
            const raw = h("button", "secondary-button", "Show raw compiler message"); raw.type = "button";
            const pre = h("pre", "eb-raw", e.raw); pre.hidden = true;
            raw.onclick = () => { pre.hidden = !pre.hidden; };
            actions.append(raw, pre);
        }
        box.append(actions);
        const skipped = result.stages.filter(s => s.status === "skipped").length;
        if (skipped) box.append(h("div", "eb-note", `Stages ${e.stage_index + 2}–6 (${skipped} stage${skipped > 1 ? "s" : ""}) were not executed, because the compiler cannot continue after this error.`));
    }

    function renderStageError(container, stage, result) {
        const e = (stage.output && stage.output.error) || result.error;
        if (!e) return;
        const box = h("div", "stage-error-box");
        box.append(h("strong", null, `${e.kind}: ${e.message}`));
        if (e.line) box.append(h("span", null, `Line ${e.line}` + (e.column ? `, column ${e.column}` : "")));
        if (e.hint) box.append(h("em", null, "💡 " + e.hint));
        container.appendChild(box);
    }

    // ------------------------------------------------------------------ AST stepper
    function splitName(node) {
        const full = String(node.name || "Node"), i = full.indexOf(": ");
        return i > 0 ? [full.slice(0, i), full.slice(i + 2)] : [full, ""];
    }

    function narrate(rec, idx, total, err) {
        if (!rec) return "Press ▶ Play (or Next) — the parser reads the tokens from left to right and adds one tree node at a time.";
        const n = rec.node;
        if (n.kind === "error") {
            return `✖ Parsing stopped here: ${n.detail}` + (n.line ? ` (line ${n.line}${n.column ? ", column " + n.column : ""})` : "") +
                ". The parser cannot continue, so the rest of the program never becomes part of the tree.";
        }
        const [kind, value] = splitName(n);
        let s = `Step ${idx}/${total}: the parser creates ${kind}` + (value ? ` “${value}”` : "") + (n.line ? ` (line ${n.line})` : "");
        if (rec.parentRec) { const [pk, pv] = splitName(rec.parentRec.node); s += ` as a child of ${pk}` + (pv ? ` “${pv}”` : "") + "."; }
        else s += " — this is the root of the tree.";
        if (idx === total && err && err.stage_index === 2) s += " The syntax is valid, so the tree is complete; the problem is found in the next stage (semantic analysis).";
        else if (idx === total && !err) s += " The tree is complete.";
        return s;
    }

    function stopPlay() {
        if (stepper && stepper.timer) { clearTimeout(stepper.timer); stepper.timer = null; }
        const b = $("astStepPlay"); if (b) b.textContent = "▶ Play";
    }

    function initStepper(result, autoplay) {
        const panel = $("astStepPanel"); panel.hidden = false;
        const err = result.error || null;
        const ctrl = renderASTTree(result.ast_tree, { step: true });
        const srcLines = result.source_lines || [];
        const pane = $("astSourcePane"); pane.replaceChildren();
        const rows = srcLines.map((t, i) => {
            const row = h("div", "src-line"); row.append(h("span", "n", String(i + 1)), h("code", null, t || " ")); pane.append(row); return row;
        });
        const slider = $("astStepSlider"); slider.max = ctrl.total; slider.value = 0;
        stepper = { ctrl, pos: 0, timer: null, total: ctrl.total, err, rows };

        // semantic errors: remember which tree nodes sit on the faulty line
        let semanticHits = [];
        if (err && err.stage_index === 2 && err.line) {
            const m = /'([^']+)'/.exec(err.message);
            const wanted = m ? m[1] : null;
            semanticHits = ctrl.nodes.filter(r => r.node.line === err.line && r.box &&
                (!wanted || String(r.node.name).includes(wanted) || String(r.node.detail || "").includes(wanted)));
        }

        const render = n => {
            const cur = ctrl.goTo(n);
            stepper.pos = ctrl.pos; slider.value = ctrl.pos;
            $("astStepCount").textContent = `${ctrl.pos} / ${ctrl.total} nodes`;
            $("astStepInfo").textContent = narrate(cur, ctrl.pos, ctrl.total, err);
            let maxLine = 0, errorShown = false;
            for (let i = 0; i < ctrl.pos; i++) {
                const nd = ctrl.nodes[i].node;
                if (nd.kind === "error") errorShown = true; else if (nd.line) maxLine = Math.max(maxLine, nd.line);
            }
            const curLine = cur && cur.node.kind !== "error" ? cur.node.line : null;
            const finished = ctrl.pos === ctrl.total;
            const syntaxErrLine = err && err.stage_index === 1 ? err.line : null;
            const semErrLine = err && err.stage_index === 2 && finished ? err.line : null;
            rows.forEach((row, i) => {
                const no = i + 1;
                row.classList.toggle("parsed", no <= maxLine && !(errorShown && no >= syntaxErrLine));
                row.classList.toggle("current", no === curLine);
                row.classList.toggle("is-error", (errorShown && no === syntaxErrLine) || no === semErrLine);
                row.classList.toggle("skipped", errorShown && syntaxErrLine && no > syntaxErrLine);
            });
            const focus = pane.querySelector(".src-line.current, .src-line.is-error");
            if (focus) pane.scrollTop = Math.max(0, focus.offsetTop - pane.clientHeight / 2);
            semanticHits.forEach(r => r.box.classList.toggle("ast-error-hit", finished));
            if (finished && !stepper.fitted) { stepper.fitted = true; setTimeout(() => { const f = $("astFit"); if (f) f.click(); }, 60); }
            if (!finished) stepper.fitted = false;
            $("astStepBack").disabled = $("astStepRestart").disabled = ctrl.pos === 0;
            $("astStepNext").disabled = $("astStepEnd").disabled = finished;
        };
        stepper.render = render;
        const play = () => {
            if (stepper.timer) { stopPlay(); return; }
            if (stepper.pos >= stepper.total) render(0);
            $("astStepPlay").textContent = "⏸ Pause";
            const tick = () => {
                if (stepper.pos >= stepper.total) { stopPlay(); return; }
                render(stepper.pos + 1);
                stepper.timer = setTimeout(tick, Number($("astStepSpeed").value));
            };
            stepper.timer = setTimeout(tick, 150);
        };
        $("astStepPlay").onclick = play;
        $("astStepNext").onclick = () => { stopPlay(); render(stepper.pos + 1); };
        $("astStepBack").onclick = () => { stopPlay(); render(stepper.pos - 1); };
        $("astStepRestart").onclick = () => { stopPlay(); render(0); };
        $("astStepEnd").onclick = () => { stopPlay(); render(stepper.total); };
        slider.oninput = () => { stopPlay(); render(Number(slider.value)); };
        render(0);
        if (autoplay) play();
    }

    // ------------------------------------------------------------------ shared small renders
    function fillTokens(tokens) {
        const list = tokens || [];
        $("tokensOutput").textContent = `${list.length} tokens were identified. See the compact table below.`;
        const types = {}; list.forEach(t => { types[t.type] = (types[t.type] || 0) + 1; });
        makeTable("tokenTableOutput", TOKEN_COLUMNS, list.slice(0, 40));
        addStripBefore("tokenTableOutput", Object.entries(types).sort((a, b) => b[1] - a[1]).map(([k, v]) => [k, v, "tok"]));
        if (list.length > 40) {
            const note = h("p", "feature-note", `Showing first 40 of ${list.length} tokens.`); $("tokenTableOutput").appendChild(note);
        }
    }

    function fillSymbols(symbols) {
        const rows = Object.entries(symbols || {}).map(([name, info]) => ({ name, type: info.type || info.kind, declared: info.declared_type || "—",
            initialized: "—", line: info.line, scope: info.scope }));
        makeTable("symbolTableOutput", [
            { key: "name", label: "Name", render: v => codeChip(v) }, { key: "type", label: "Kind", render: v => pill(v, "sym") },
            { key: "line", label: "Line", render: v => numBadge(v) }, { key: "scope", label: "Scope", render: v => { const c = h("span", "cell-scope", v ?? "—"); return c; } }
        ], rows);
    }

    // ------------------------------------------------------------------ failure / success entry points
    function showFailure(result) {
        lastResult = result;
        const e = result.error, si = e.stage_index;
        renderStageStrip(result); renderErrorBanner(result); setErrorLine(e.line);
        // summary tiles
        const sm = result.summary || {};
        [["summaryTokens", sm.token_count], ["summaryStatements", "—"], ["summarySymbols", "—"], ["summaryInstructions", "—"]].forEach(([id, v]) => { const x = $(id); if (x) x.textContent = v ?? "—"; });
        // cards
        fillTokens(result.tokens);
        if (si === 0) setCardState(0, "error", `${e.kind}: ${e.message}` + (e.line ? ` (line ${e.line})` : "") + " — only the tokens before the error were recognized.");
        if (si >= 1 && result.ast_tree && si !== 0) {
            $("astOutput").textContent = si === 1 ? "The parser stopped at a syntax error. The tree below contains only what was parsed before it."
                                                  : "The syntax is valid — the full tree was built.";
            initStepper(result, true);
            if (si === 1) setCardState(1, "error", `${e.kind}: ${e.message}` + (e.line ? ` (line ${e.line})` : "") + " — the tree stops at the error node.");
        } else {
            setCardState(1, "skipped", `Not executed — stage 1 (Lexical Analysis) failed first.`);
            const t = $("astTree"); if (t) t.textContent = "No AST: the compiler stopped before the parser could run.";
        }
        if (si === 2) {
            setCardState(2, "error", `${e.kind}: ${e.message}` + (e.line ? ` (line ${e.line})` : ""));
            const st = (result.stages[2].output.report || {}).symbols || result.symbol_table || {};
            fillSymbols(st);
            $("symbolOutput").textContent = "Semantic analysis found an error, so no complete symbol table / type information was produced.";
        } else if (si < 2) {
            setCardState(2, "skipped", `Not executed — compilation stopped at stage ${si + 1} (${e.stage_name}).`);
        }
        for (let i = 3; i < 6; i++) setCardState(i, "skipped", `Not executed — compilation stopped at stage ${si + 1} (${e.stage_name}).`);
        const lab = $("optimizationLab");
        if (lab) { lab.replaceChildren(h("p", "feature-note", "No optimization was performed because the compiler stopped earlier. Fix the error shown above and compile again.")); }
        document.getElementById("results").scrollIntoView({ behavior: "smooth", block: "start" });
    }

    function showSuccess(result) {
        lastResult = result;
        renderStageStrip(result);
        for (let i = 0; i < 6; i++) setCardState(i, "ok");
        if (result.ast_tree) initStepper(result, true);
        renderOptimizationLab(result);
    }

    // ------------------------------------------------------------------ optimization lab
    const REASON_LABEL = { constant_folding: "Constant folding", constant_propagation: "Constant propagation", algebraic_simplification: "Algebraic simplification",
        branch_folding: "Branch folding", unreachable_code: "Unreachable code", control_flow_cleanup: "Control-flow cleanup", dead_code_elimination: "Dead code",
        optimized_away: "Optimized away", simplified: "Simplified", optimized_form: "New form" };
    const STATUS_LABEL = { kept: "unchanged", modified: "changed", removed: "removed", structure: "no code", blank: "", comment: "" };

    function statTile(value, label, cls) {
        const t = h("div", "opt-tile " + (cls || "")); t.append(h("strong", null, String(value)), h("span", null, label)); return t;
    }
    function lineList(nums) {
        if (!nums.length) return "none";
        const parts = []; let a = nums[0], b = nums[0];
        for (let i = 1; i <= nums.length; i++) {
            if (nums[i] === b + 1) { b = nums[i]; continue; }
            parts.push(a === b ? String(a) : `${a}–${b}`); a = b = nums[i];
        }
        return parts.join(", ");
    }

    function renderOptimizationLab(result) {
        const host = $("optimizationLab"); if (!host) return;
        host.replaceChildren();
        const sv = result.source_view;
        if (!sv) {
            host.append(h("div", "opt-unavailable",
                "Source-level before/after view is available for Python, C and C++. For this language the intermediate code is only structural " +
                "(not executable three-address code), so the optimizer is intentionally not run — nothing is faked."));
            return;
        }
        const st = sv.stats, events = sv.events || [], lines = sv.lines;
        host.append(h("h4", "opt-lab-title", "Your source code — before vs after optimization"));

        const tiles = h("div", "opt-tiles");
        tiles.append(statTile(st.code_lines_before, "code lines before"), statTile(st.code_lines_after, "code lines after", "good"),
            statTile(st.removed_lines, "lines removed", st.removed_lines ? "bad" : ""), statTile(st.modified_lines, "lines simplified", st.modified_lines ? "warn" : ""),
            statTile(st.unchanged_lines, "lines unchanged"), statTile(st.reduction_percent + "%", "smaller"));
        host.append(tiles);
        const bar = h("div", "opt-bar-lab"); const fill = h("i"); fill.style.width = (st.code_lines_before ? Math.max(3, 100 * st.code_lines_after / st.code_lines_before) : 100) + "%";
        bar.append(fill); host.append(bar);

        const facts = h("div", "opt-facts");
        facts.append(h("p", null, `Lines that survive: ${lineList(st.surviving_lines)}`));
        facts.append(h("p", "rm", `Lines removed: ${lineList(st.removed_line_numbers)}`));
        facts.append(h("p", "md", `Lines simplified: ${lineList(st.modified_line_numbers)}`));
        const rep = result.optimization_report || {};
        facts.append(h("p", null, `Intermediate instructions: ${rep.instructions_before ?? (result.tac || []).length} → ${rep.instructions_after ?? (result.optimized_tac || []).length}`));
        host.append(facts);

        // ---- replay controls
        const ctl = h("div", "opt-controls");
        const mk = (txt, title) => { const b = h("button", "step-btn", txt); b.type = "button"; b.title = title || ""; return b; };
        const bRestart = mk("⏮", "Before optimization"), bBack = mk("◀ Back"), bPlay = mk("▶ Replay optimization", "Play the optimizer step by step"),
              bNext = mk("Next ▶"), bEnd = mk("⏭", "Final result");
        bPlay.classList.add("step-play");
        const slider = document.createElement("input"); slider.type = "range"; slider.min = 0; slider.max = events.length; slider.value = events.length;
        const count = h("span", "step-count", "");
        ctl.append(bRestart, bBack, bPlay, bNext, bEnd, slider, count); host.append(ctl);
        const narr = h("div", "step-info opt-narration"); host.append(narr);

        const legend = h("div", "opt-legend");
        [["kept", "unchanged"], ["modified", "simplified"], ["removed", "removed"], ["structure", "no executable code"]].forEach(([c, t]) => legend.append(h("span", "lg lg-" + c, t)));
        host.append(legend);

        const cols = h("div", "opt-columns");
        const left = h("div", "opt-col"), right = h("div", "opt-col");
        const lh = h("div", "opt-col-title"), rh = h("div", "opt-col-title");
        const lbody = h("div", "opt-code"), rbody = h("div", "opt-code");
        left.append(lh, lbody); right.append(rh, rbody); cols.append(left, right); host.append(cols);

        // per line: index of first / last event touching it
        const firstEv = {}, lastEv = {};
        events.forEach((e, i) => { if (e.line == null) return; if (firstEv[e.line] === undefined) firstEv[e.line] = i + 1; lastEv[e.line] = i + 1; });

        const lineState = (ln, k) => {
            if (!["kept", "modified", "removed"].includes(ln.status)) return ln.status;
            if (lastEv[ln.no] === undefined) return ln.status;
            if (k >= lastEv[ln.no]) return ln.status;
            if (k >= firstEv[ln.no]) return "working";
            return "pending";
        };
        const changeChips = (ln, k, parent) => {
            const items = (ln.changes || []).filter(c => c.event <= k);
            items.slice(-3).forEach(c => {
                const chip = h("span", "opt-chip");
                chip.append(h("b", null, c.title + ": "), h("code", null, c.after === null ? `${c.before}  ✂` : `${c.before} → ${c.after}`));
                parent.append(chip);
            });
        };
        const draw = k => {
            lh.textContent = `Before — your code (${st.code_lines_before} code lines)`;
            rbody.replaceChildren(); lbody.replaceChildren();
            const curEv = k > 0 ? events[k - 1] : null;
            let visibleAfter = 0;
            lines.forEach(ln => {
                const state = lineState(ln, k);
                const row = h("div", "opt-row s-" + state + (curEv && curEv.line === ln.no ? " is-current" : ""));
                row.append(h("span", "n", String(ln.no)), h("code", null, ln.text || " "));
                const tag = STATUS_LABEL[ln.status];
                if (tag && state !== "pending" && state !== "working" && ln.status !== "kept") row.append(h("em", "tag", tag + (ln.reason_title && ln.status !== "structure" ? ` · ${ln.reason_title}` : "")));
                lbody.append(row);
                if (["blank", "comment", "structure"].includes(ln.status)) {
                    if (ln.status === "structure") { visibleAfter++; const r2 = h("div", "opt-row s-structure"); r2.append(h("span", "n", String(ln.no)), h("code", null, ln.text || " ")); rbody.append(r2); }
                    return;
                }
                if (state === "removed") return;                       // gone from the optimized program
                visibleAfter++;
                const done = state === "modified" || (state === "kept" && ln.status === "modified");
                const r = h("div", "opt-row s-" + (state === "pending" ? "kept" : state) + (curEv && curEv.line === ln.no ? " is-current" : ""));
                r.append(h("span", "n", String(ln.no)));
                const showNew = ln.new_text !== null && ln.new_text !== undefined && (k >= (lastEv[ln.no] ?? 0));
                const text = showNew ? ln.text.slice(0, ln.text.length - ln.text.trimStart().length) + ln.new_text : ln.text;
                r.append(h("code", null, text || " "));
                if (ln.mode_ir || (ln.ir_after && ln.ir_after.length && (state === "modified" || done) && ln.new_text == null)) {
                    const ir = h("div", "opt-ir"); ln.ir_after.slice(0, 6).forEach(x => ir.append(h("code", null, x))); r.append(ir);
                }
                if (state === "working" || state === "modified") changeChips(ln, k, r);
                rbody.append(r);
            });
            rh.textContent = `After — what is left (${visibleAfter} code lines)`;
            const focus = lbody.querySelector(".is-current"); if (focus) lbody.scrollTop = Math.max(0, focus.offsetTop - lbody.clientHeight / 2);
            slider.value = k; count.textContent = `step ${k} / ${events.length}`;
            if (!events.length) narr.textContent = "The optimizer found nothing to change in this program — every line is already as simple as it can be.";
            else if (k === 0) narr.textContent = "Before optimization: this is your original program. Press “Replay optimization” to watch each step.";
            else {
                const e = events[k - 1];
                const what = e.after === null ? `removes “${e.before}”` : `rewrites “${e.before}” → “${e.after}”`;
                narr.textContent = `Step ${k}/${events.length} · ${e.title}` + (e.line ? ` · line ${e.line}` : "") + ` — the optimizer ${what}.` + (k === events.length ? " That was the last step." : "");
            }
            bBack.disabled = bRestart.disabled = k === 0; bNext.disabled = bEnd.disabled = k === events.length;
            evList.querySelectorAll("li").forEach((li, i) => li.classList.toggle("on", i === k - 1));
        };

        // ---- step list
        const evList = h("ol", "opt-events");
        events.slice(0, 400).forEach((e, i) => {
            const li = h("li"); li.append(h("span", "kind k-" + e.kind, e.title), h("span", "ln", e.line != null ? `line ${e.line}` : "—"),
                h("code", null, e.after === null ? `${e.before}  ✂ removed` : `${e.before} → ${e.after}`));
            li.onclick = () => { stopLab(); optLab.k = i + 1; draw(optLab.k); };
            evList.append(li);
        });

        optLab = { k: events.length, timer: null };
        const stopLab = () => { if (optLab.timer) { clearTimeout(optLab.timer); optLab.timer = null; } bPlay.textContent = "▶ Replay optimization"; };
        bPlay.onclick = () => {
            if (optLab.timer) { stopLab(); return; }
            if (optLab.k >= events.length) optLab.k = 0;
            draw(optLab.k); bPlay.textContent = "⏸ Pause";
            const tick = () => { if (optLab.k >= events.length) { stopLab(); return; } optLab.k++; draw(optLab.k); optLab.timer = setTimeout(tick, 900); };
            optLab.timer = setTimeout(tick, 600);
        };
        bNext.onclick = () => { stopLab(); optLab.k = Math.min(events.length, optLab.k + 1); draw(optLab.k); };
        bBack.onclick = () => { stopLab(); optLab.k = Math.max(0, optLab.k - 1); draw(optLab.k); };
        bRestart.onclick = () => { stopLab(); optLab.k = 0; draw(0); };
        bEnd.onclick = () => { stopLab(); optLab.k = events.length; draw(events.length); };
        slider.oninput = () => { stopLab(); optLab.k = Number(slider.value); draw(optLab.k); };

        if (events.length) {
            const det = document.createElement("details"); det.className = "opt-steps"; det.open = events.length <= 14;
            const sum = document.createElement("summary"); sum.textContent = `All optimization steps (${events.length}) — click one to jump to it`;
            det.append(sum, evList); host.append(det);
        }
        draw(events.length);

        // ---- intermediate-code diff
        const diff = result.ir_diff || [];
        if (diff.length) {
            const det = document.createElement("details"); det.className = "opt-ir-diff";
            const sum = document.createElement("summary"); sum.textContent = "Intermediate code (TAC) — instruction by instruction"; det.append(sum);
            const wrap = h("div", "ir-diff");
            const head = h("div", "ir-row ir-head"); head.append(h("span", null, "Before"), h("span", null, "After"), h("span", null, "")); wrap.append(head);
            diff.slice(0, 500).forEach(r => {
                const row = h("div", "ir-row s-" + r.status);
                row.append(h("code", null, r.before ?? ""), h("code", null, r.after ?? (r.status === "removed" ? "— removed —" : "")),
                    h("em", null, r.status === "kept" ? "" : (r.line ? `L${r.line} · ` : "") + (REASON_LABEL[r.reason] || r.status)));
                wrap.append(row);
            });
            det.append(wrap); host.append(det);
        }
    }

    function renderOptimizationSummaryInStage(container, result) {
        const sv = result.source_view; if (!sv) return;
        const st = sv.stats;
        const box = h("div", "stage-opt-summary");
        box.append(h("strong", null, `${st.code_lines_before} code lines → ${st.code_lines_after} after optimization`));
        box.append(h("span", null, `Surviving lines: ${lineList(st.surviving_lines)}`));
        box.append(h("span", null, `Removed lines: ${lineList(st.removed_line_numbers)} · simplified lines: ${lineList(st.modified_line_numbers)}`));
        box.append(h("em", null, "Open the “Optimized Intermediate Code” card for the step-by-step replay."));
        container.appendChild(box);
    }

    return { reset, showFailure, showSuccess, renderStageError, renderOptimizationSummaryInStage, goToLine };
})();


// ==========================================================================
// Sample programs: optimization demo + one program per kind of compile error
// ==========================================================================
window.EXAMPLE_VARIANTS = {
    python: {
        optimize: `# Optimization demo: folding, propagation, dead code, constant branches
def area(radius):
    pi = 3 + 0.14
    scale = 2 * 3
    unused = 99
    return pi * radius * radius
    print("never runs")

width = 4 * 5
height = width + 10
if 1 > 2:
    print("dead branch")
else:
    print("alive branch")
print(width, height, area(2))
`,
        syntax: `x = 10
y = 20

def add(a, b):
    return a + b

total = add(x, y
print(total)
`,
        lexical: `x = 5
name = "Ali
print(name)
`,
        semantic: `price = 100
tax = price * 0.15
print(price + taks)
`
    },
    c: {
        optimize: `#include <stdio.h>

int main() {
    int a = 2 * 3;
    int unused = 99;
    int b = a + 4;
    int limit = 5 + 5;
    if (0) {
        printf("never printed\\n");
    }
    for (int i = 0; i < 3; i++) {
        b += i;
    }
    printf("b = %d, limit = %d\\n", b, limit);
    return 0;
}
`,
        syntax: `#include <stdio.h>

int main() {
    int sum = 0;
    for (int i = 1; i <= 5; i++) {
        sum += i;
        printf("%d\\n", sum)
    }
    return 0;
}
`,
        lexical: `#include <stdio.h>

int main() {
    int x = 5;
    printf("Value is %d\\n, x);
    return 0;
}
`,
        semantic: `#include <stdio.h>

int main() {
    int count = 3;
    printf("%d\\n", cont);
    return 0;
}
`
    },
    cpp: {
        optimize: `#include <iostream>
using namespace std;

int main() {
    int a = 2 * 3;
    int unused = 99;
    int b = a + 4;
    if (0) {
        cout << "never printed" << endl;
    }
    for (int i = 0; i < 3; i++) {
        b += i;
    }
    cout << "b = " << b << endl;
    return 0;
}
`,
        syntax: `#include <iostream>
using namespace std;

int main() {
    int a = 3;
    int b = 4;
    cout << a + b << endl
    return 0;
}
`,
        lexical: `#include <iostream>
using namespace std;

int main() {
    cout << "Hello << endl;
    return 0;
}
`,
        semantic: `#include <iostream>
using namespace std;

int main() {
    int total = 10;
    cout << totl << endl;
    return 0;
}
`
    },
    java: {
        syntax: `public class Main {
    public static void main(String[] args) {
        int a = 5;
        int b = 6
        System.out.println(a + b);
    }
}
`,
        lexical: `public class Main {
    public static void main(String[] args) {
        System.out.println("Hello);
    }
}
`,
        semantic: `public class Main {
    public static void main(String[] args) {
        int count = 5;
        System.out.println(cont);
    }
}
`
    },
    javascript: {
        syntax: `function add(a, b) {
  return a + b;
}
const total = add(2, 3;
console.log(total);
`,
        lexical: `const name = "Ali;
console.log(name);
`
    }
};
