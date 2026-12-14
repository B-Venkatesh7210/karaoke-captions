import { cssFontFamily, ensureFont, fontScale } from "./fonts.js";
import { activeWord, lineAt, packStackRows } from "./layout.js";
import { state } from "./state.js";
import { $, hexToRgba } from "./util.js";

/**
 * HTML approximation of what libass draws, for instant feedback while
 * styling and playing. "Exact render" swaps in the real libass frame.
 */
export class Preview {
  constructor() {
    this.wrap = $("#stageWrap");
    this.stage = $("#stage");
    this.canvas = $("#canvas");
    this.layer = $("#captionLayer");
    this.exactImg = $("#exactImg");
    this.badge = $("#stageBadge");
    this.key = null;
    this.version = 0;
    this.fillWords = [];
    new ResizeObserver(() => this.fit()).observe(this.wrap);
  }

  fit() {
    const { width: W, height: H } = state.style;
    const box = this.wrap.getBoundingClientRect();
    if (!box.width || !box.height || !W || !H) return;
    const scale = Math.min(box.width / W, box.height / H);
    this.stage.style.width = `${Math.floor(W * scale)}px`;
    this.stage.style.height = `${Math.floor(H * scale)}px`;
    this.canvas.style.width = `${W}px`;
    this.canvas.style.height = `${H}px`;
    this.canvas.style.transform = `scale(${scale})`;
  }

  /** Recompute CSS from the style; call when the style changes. */
  applyStyle() {
    const s = state.style;
    ensureFont(s.font_family).then((ok) => ok && this.invalidate());
    const box = s.background === "box";
    const outline = s.background === "outline";
    const d = s.shadow_depth || 0;
    const soft = Math.max(d * 1.4, s.blur * 2, 2);
    const shade = hexToRgba(s.shadow_color, s.shadow_opacity);
    const shadow = d > 0
      ? `${d * 0.4}px ${d * 0.7}px ${soft}px ${shade}, ${d}px ${d}px ${soft * 1.6}px ${shade}`
      : (s.blur > 0 ? `0 0 ${s.blur * 3}px ${shade}` : "");

    const line = {
      left: `${s.margin_h}px`,
      right: `${s.margin_h}px`,
      fontFamily: cssFontFamily(s.font_family),
      fontSize: `${s.font_size * fontScale(s.font_family)}px`,
      lineHeight: `${s.font_size * 0.95}px`,
      fontWeight: s.bold ? "800" : "400",
      fontStyle: s.italic ? "italic" : "normal",
      letterSpacing: `${s.letter_spacing}px`,
      textTransform: s.uppercase ? "uppercase" : "none",
      top: "", bottom: "", transform: "",
    };
    const edge = Math.max(0, s.margin_v - (box ? s.padding_y : 0));
    if (s.position === "bottom") line.bottom = `${edge}px`;
    else if (s.position === "top") line.top = `${edge}px`;
    else { line.top = "50%"; line.transform = "translateY(-50%)"; }

    const boxCss = box
      ? { background: hexToRgba(s.box_color, s.box_opacity), padding: `${s.padding_y}px ${s.padding_x}px`, boxShadow: shadow }
      : { background: "transparent", padding: "0", boxShadow: "" };

    const word = {
      webkitTextStroke: outline && s.outline_width > 0 ? `${s.outline_width * 2}px ${s.outline_color}` : "",
      paintOrder: "stroke fill",
      textShadow: !box ? shadow : "",
      filter: s.blur > 0 && !box ? `blur(${Math.min(0.4, s.blur * 0.08)}px)` : "",
    };

    this.css = {
      line,
      box: boxCss,
      word,
      text: hexToRgba(s.text_color, s.text_opacity),
      highlight: s.highlight_color,
      scale: s.active_scale,
      mode: s.highlight_mode,
      italic: !!s.italic,
      highlightItalic: !!s.highlight_italic,
      stack: s.highlight_mode === "emphasis" && !!s.stack_layout,
      stackGap: s.stack_gap ?? 0.88,
      fontSize: s.font_size,
      fontScale: fontScale(s.font_family),
      wordSpacing: s.word_spacing || 0,
      stackWords: s.stack_words ?? 1,
      stackHero: !!s.stack_hero,
    };
    this.fit();
    this.invalidate();
  }

  invalidate() {
    this.version++;
    this.key = null;
  }

  render(t) {
    if (!this.css) this.applyStyle();
    const lines = state.lines;
    const words = state.words;
    const li = lineAt(lines, t);
    if (li < 0) {
      if (this.key !== "none") {
        this.layer.replaceChildren();
        this.key = "none";
      }
      return;
    }
    const line = lines[li];
    const emphasis = this.css.mode === "emphasis";
    const fill = this.css.mode === "fill";
    const active = emphasis ? -1 : activeWord(words, line, t);
    const key = (fill || emphasis) ? `${this.version}:${li}` : `${this.version}:${li}:${active}`;

    if (key !== this.key) {
      this.key = key;
      this.build(line, active);
    }
    if (fill) this.updateFill(line, t);
  }

  build(line, active) {
    const { css } = this;
    const words = state.words;
    const lineEl = document.createElement("div");
    lineEl.className = css.stack ? "cap-line stacked" : "cap-line";
    Object.assign(lineEl.style, css.line);
    const box = document.createElement("span");
    box.className = "cap-box";
    Object.assign(box.style, css.box);
    this.fillWords = [];

    if (css.stack) {
      const phrase = words.slice(line.from, line.to + 1);
      const rows = packStackRows(phrase, {
        stack_layout: true,
        stack_words: css.stackWords,
        stack_hero: css.stackHero,
      });
      const rowH = Math.max(8, css.fontSize * css.stackGap);
      box.style.display = "flex";
      box.style.flexDirection = "column";
      box.style.alignItems = "center";
      for (const row of rows) {
        const rowEl = document.createElement("div");
        rowEl.className = "cap-row";
        rowEl.style.minHeight = `${rowH}px`;
        row.forEach((w, ri) => {
          if (ri) rowEl.append(this.wordGap());
          rowEl.append(this.wordSpan(w));
        });
        box.append(rowEl);
      }
    } else {
      for (let i = line.from; i <= line.to; i++) {
        if (i > line.from) box.append(this.wordGap());
        box.append(this.wordSpan(words[i], i, active));
      }
    }
    lineEl.append(box);
    this.layer.replaceChildren(lineEl);
  }

  wordGap() {
    const gap = this.css.wordSpacing || 0;
    if (!gap) return document.createTextNode(" ");
    const sep = document.createElement("span");
    sep.className = "cap-gap";
    sep.style.display = "inline-block";
    sep.style.width = `${Math.max(1, (this.css.fontSize * 0.25) + gap)}px`;
    return sep;
  }

  wordBasePx(word) {
    const { css } = this;
    const base = word.font_size != null ? word.font_size : css.fontSize;
    const lineScale = (word.line_scale != null ? word.line_scale : 100) / 100;
    return base * lineScale * (css.fontScale || 1);
  }

  wordSpan(word, index = -1, active = -1) {
    const { css } = this;
    const span = document.createElement("span");
    span.className = "cap-w";
    span.textContent = word.text;
    Object.assign(span.style, css.word);
    const basePx = this.wordBasePx(word);
    span.style.fontSize = `${basePx}px`;
    if (css.mode === "fill") {
      span.classList.add("cap-fill");
      span.style.color = css.text;
      const sweep = document.createElement("span");
      sweep.className = "cap-sweep";
      sweep.textContent = word.text;
      Object.assign(sweep.style, css.word);
      sweep.style.textShadow = "none";
      sweep.style.color = css.highlight;
      sweep.style.fontSize = `${basePx}px`;
      span.append(sweep);
      this.fillWords.push({ sweep, i: index });
    } else if (css.mode === "emphasis") {
      const lit = !!word.emphasis;
      span.style.color = lit ? css.highlight : css.text;
      if (css.highlightItalic) span.style.fontStyle = lit ? "italic" : (css.italic ? "italic" : "normal");
      if (lit && css.scale !== 100) span.style.fontSize = `${basePx * (css.scale / 100)}px`;
    } else {
      const lit = index === active || (css.mode === "progressive" && index < active);
      span.style.color = lit ? css.highlight : css.text;
      if (css.highlightItalic) span.style.fontStyle = lit ? "italic" : (css.italic ? "italic" : "normal");
      if (index === active && css.scale !== 100) span.style.fontSize = `${basePx * (css.scale / 100)}px`;
    }
    return span;
  }

  updateFill(line, t) {
    const words = state.words;
    for (const { sweep, i } of this.fillWords) {
      const w = words[i];
      const end = i < line.to ? words[i + 1].start : w.end;
      const p = end > w.start ? Math.max(0, Math.min(1, (t - w.start) / (end - w.start))) : t >= w.start ? 1 : 0;
      sweep.style.clipPath = `inset(-50% ${(100 - p * 100).toFixed(1)}% -50% 0)`;
    }
  }

  showExact(url) {
    if (this.exactImg.dataset.url) URL.revokeObjectURL(this.exactImg.dataset.url);
    this.exactImg.src = url;
    this.exactImg.dataset.url = url;
    this.exactImg.hidden = false;
    this.layer.style.visibility = "hidden";
    this.setBadge("Exact render (libass)", "exact");
  }

  hideExact() {
    this.exactImg.hidden = true;
    this.layer.style.visibility = "";
    this.setBadge("Live preview");
  }

  setBadge(text, cls = "") {
    this.badge.textContent = text;
    this.badge.className = `stage-badge ${cls}`;
  }
}
