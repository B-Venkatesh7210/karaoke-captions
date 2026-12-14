from dataclasses import replace

from .colors import ass_color, ass_inline_color, opacity_to_alpha
from .layout import Line, Word, build_lines, pack_stack_rows
from .style import Style

ALIGNMENT = {"bottom": 2, "center": 5, "top": 8}

# libass draws one opaque box per run of identically styled text, so a line
# whose words change color gets overlapping boxes (visible as darker seams when
# the box is translucent). The box is therefore drawn on its own layer from a
# single uniform run, with the colored words layered on top.
BOX_LAYER, TEXT_LAYER = 0, 1


def ass_time(seconds: float) -> str:
    cs = max(0, round(seconds * 100))
    h, rem = divmod(cs, 360000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def escape_text(text: str) -> str:
    return text.replace("\\", "/").replace("{", "(").replace("}", ")")


def _num(value: float) -> str:
    value = float(value)
    return str(int(value)) if value.is_integer() else f"{value:g}"


def _style_row(name: str, style: Style, primary: str, secondary: str, outline_colour: str,
               back_colour: str, border_style: int, outline: float, shadow: float) -> str:
    values = [
        name,
        style.font_family.replace(",", " "),
        style.font_size,
        primary,
        secondary,
        outline_colour,
        back_colour,
        -1 if style.bold else 0,
        -1 if style.italic else 0,
        0,
        0,
        100,
        100,
        _num(style.letter_spacing),
        0,
        border_style,
        _num(outline),
        _num(shadow),
        ALIGNMENT[style.position],
        style.margin_h,
        style.margin_h,
        style.margin_v,
        1,
    ]
    return "Style: " + ",".join(str(v) for v in values)


def _style_rows(style: Style) -> list[str]:
    if style.highlight_mode == "fill":
        primary = ass_color(style.highlight_color)
        secondary = ass_color(style.text_color, style.text_opacity)
    else:
        primary = ass_color(style.text_color, style.text_opacity)
        secondary = ass_color(style.highlight_color)
    shadow_colour = ass_color(style.shadow_color, style.shadow_opacity)
    outline_colour = ass_color(style.outline_color)

    if style.background == "box":
        box_colour = ass_color(style.box_color, style.box_opacity)
        return [
            _style_row("Text", style, primary, secondary, outline_colour, shadow_colour, 1, 0, 0),
            _style_row("Box", style, ass_color("#000000", 0), ass_color("#000000", 0), box_colour, shadow_colour,
                       3, max(style.padding_x, style.padding_y), style.shadow_depth),
        ]
    outline = style.outline_width if style.background == "outline" else 0
    return [_style_row("Text", style, primary, secondary, outline_colour, shadow_colour, 1, outline, style.shadow_depth)]


def _display(word: Word, style: Style) -> str:
    text = escape_text(word.text)
    return text.upper() if style.uppercase else text


def _word_font_size(word: Word, style: Style) -> int:
    base = int(word.font_size) if word.font_size is not None else style.font_size
    scale = int(word.line_scale) if word.line_scale is not None else 100
    return max(4, int(round(base * scale / 100)))


def _blur_prefix(style: Style) -> str:
    return f"{{\\blur{_num(style.blur)}}}" if style.blur > 0 else ""


def _word_gap(style: Style) -> str:
    """Separator between words; word_spacing adjusts gap beyond a normal space (px)."""
    gap = float(style.word_spacing or 0)
    if abs(gap) < 0.5:
        return " "
    base = max(1.0, style.font_size * 0.25)
    target = max(1.0, base + gap)
    scale = max(1, min(800, round(100 * target / base)))
    return f"{{\\fscx{scale}\\bord0\\shad0\\1a&HFF&}} {{\\fscx100}}"


def _join_parts(parts: list[str], style: Style) -> str:
    return _word_gap(style).join(parts) if parts else ""


def _styled_word(word: Word, style: Style, *, tag: str = "", scale: int = 100, karaoke: str = "") -> str:
    """One word with optional color/italic tags, per-word \\fs, and active scale."""
    fs = _word_font_size(word, style)
    text = _display(word, style)
    bits = f"{tag}\\fs{fs}" if tag else f"\\fs{fs}"
    if karaoke:
        return f"{{{karaoke}{bits}}}{text}"
    if scale != 100:
        return f"{{{bits}\\fscx{scale}\\fscy{scale}}}{text}{{\\fscx100\\fscy100}}"
    return f"{{{bits}}}{text}"


def _box_text(words: list[Word], style: Style, active: int | None = None, emphasize: bool = False) -> str:
    parts = []
    scale = style.active_scale
    for k, word in enumerate(words):
        grow = (emphasize and word.emphasis) or (not emphasize and k == active)
        parts.append(_styled_word(word, style, scale=scale if grow and scale != 100 else 100))
    return f"{{\\xbord{style.padding_x}\\ybord{style.padding_y}\\1a&HFF&}}" + _join_parts(parts, style)


def _stack_anchor(style: Style) -> tuple[float, float]:
    r"""Center X and block-anchor Y for stacked \pos rows."""
    x = style.width / 2
    half = style.font_size * 0.5
    if style.position == "top":
        y = style.margin_v + half
    elif style.position == "bottom":
        y = style.height - style.margin_v - half
    else:
        y = style.height / 2
    return x, y


def _stack_row_ys(style: Style, n_rows: int) -> list[float]:
    """Y centers for each stacked row, keeping the block anchored by style.position."""
    if n_rows <= 0:
        return []
    _, anchor = _stack_anchor(style)
    step = style.font_size * style.stack_gap
    if n_rows == 1:
        return [anchor]
    span = (n_rows - 1) * step
    if style.position == "top":
        first = anchor
        return [first + i * step for i in range(n_rows)]
    if style.position == "bottom":
        last = anchor
        first = last - span
        return [first + i * step for i in range(n_rows)]
    first = anchor - span / 2
    return [first + i * step for i in range(n_rows)]


def _emphasis_row_text(words: list[Word], style: Style) -> str:
    text_c = ass_inline_color(style.text_color)
    hl_c = ass_inline_color(style.highlight_color)
    scale = style.active_scale
    dim = style.text_opacity < 100
    dim_alpha = f"\\1a&H{opacity_to_alpha(style.text_opacity):02X}&"
    parts = []
    for word in words:
        lit = word.emphasis
        tag = f"\\c{hl_c if lit else text_c}"
        if dim:
            tag += "\\1a&H00&" if lit else dim_alpha
        if style.highlight_italic:
            tag += "\\i1" if lit else "\\i0"
        parts.append(_styled_word(word, style, tag=tag, scale=scale if lit and scale != 100 else 100))
    return _join_parts(parts, style)


def _word_events(line: Line, style: Style) -> list[tuple[int, str, float, float, str]]:
    events = []
    text_c = ass_inline_color(style.text_color)
    hl_c = ass_inline_color(style.highlight_color)
    scale = style.active_scale
    dim = style.text_opacity < 100
    dim_alpha = f"\\1a&H{opacity_to_alpha(style.text_opacity):02X}&"
    box = style.background == "box"
    prefix = _blur_prefix(style)

    if box and scale == 100:
        events.append((BOX_LAYER, "Box", line.start, line.end, _box_text(line.words, style)))

    for j, current in enumerate(line.words):
        start = current.start
        end = line.words[j + 1].start if j + 1 < len(line.words) else line.end
        if end - start < 0.01:
            continue
        parts = []
        for k, word in enumerate(line.words):
            active = k == j
            lit = active or (style.highlight_mode == "progressive" and k < j)
            tag = f"\\c{hl_c if lit else text_c}"
            if dim:
                tag += "\\1a&H00&" if lit else dim_alpha
            if style.highlight_italic:
                tag += "\\i1" if lit else "\\i0"
            parts.append(_styled_word(word, style, tag=tag, scale=scale if active and scale != 100 else 100))
        events.append((TEXT_LAYER, "Text", start, end, prefix + _join_parts(parts, style)))
        if box and scale != 100:
            events.append((BOX_LAYER, "Box", start, end, _box_text(line.words, style, active=j)))
    return events


def _fill_events(line: Line, style: Style) -> list[tuple[int, str, float, float, str]]:
    parts = []
    for j, word in enumerate(line.words):
        nxt = line.words[j + 1].start if j + 1 < len(line.words) else word.end
        duration = max(0, round(nxt * 100) - round(word.start * 100))
        parts.append(_styled_word(word, style, karaoke=f"\\kf{duration}"))
    text = _blur_prefix(style) + _join_parts(parts, style)
    events = [(TEXT_LAYER, "Text", line.start, line.end, text)]
    if style.background == "box":
        events.append((BOX_LAYER, "Box", line.start, line.end, _box_text(line.words, style)))
    return events


def _emphasis_events(line: Line, style: Style) -> list[tuple[int, str, float, float, str]]:
    """Whole phrase stays on screen; impact words keep accent color and size the entire time.

    With stack_layout, the phrase becomes a vertical motion-graphics block: each row is its
    own Dialogue with \\pos so leading stays tight and export matches the preview.
    """
    rows = pack_stack_rows(line.words, style)
    prefix = _blur_prefix(style)
    box = style.background == "box"

    if not style.stack_layout or len(rows) <= 1:
        text = prefix + _emphasis_row_text(line.words, style)
        events = [(TEXT_LAYER, "Text", line.start, line.end, text)]
        if box:
            events.append((BOX_LAYER, "Box", line.start, line.end, _box_text(line.words, style, emphasize=True)))
        return events

    cx, _ = _stack_anchor(style)
    ys = _stack_row_ys(style, len(rows))
    events: list[tuple[int, str, float, float, str]] = []
    for row, y in zip(rows, ys):
        pos = f"{{\\an5\\pos({_num(cx)},{_num(y)})}}"
        events.append((TEXT_LAYER, "Text", line.start, line.end, pos + prefix + _emphasis_row_text(row, style)))
        if box:
            events.append((BOX_LAYER, "Box", line.start, line.end, pos + _box_text(row, style, emphasize=True)))
    return events


def write_ass_files(path, words: list[Word], style: Style, title: str = "Karaoke Captions") -> None:
    """Write the captions and the matching coverage matte used for transparent renders."""
    from .media import matte_path

    path.write_text(build_ass(words, style, title=title), "utf-8")
    matte_path(path).write_text(build_matte_ass(words, style), "utf-8")


def build_matte_ass(words: list[Word], style: Style) -> str:
    """Same captions with every color white: rendered on black, luma equals coverage (alpha)."""
    white = {k: "#FFFFFF" for k in ("text_color", "highlight_color", "box_color", "outline_color", "shadow_color")}
    return build_ass(words, replace(style, **white), title="matte")


def build_ass(words: list[Word], style: Style, title: str = "Karaoke Captions") -> str:
    lines = build_lines(words, style)
    out = [
        "[Script Info]",
        f"Title: {title}",
        "ScriptType: v4.00+",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        f"PlayResX: {style.width}",
        f"PlayResY: {style.height}",
        "YCbCr Matrix: None",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        *_style_rows(style),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for line in lines:
        if style.highlight_mode == "fill":
            events = _fill_events(line, style)
        elif style.highlight_mode == "emphasis":
            events = _emphasis_events(line, style)
        else:
            events = _word_events(line, style)
        for layer, name, start, end, text in events:
            out.append(f"Dialogue: {layer},{ass_time(start)},{ass_time(end)},{name},,0,0,0,,{text}")
    return "\n".join(out) + "\n"
