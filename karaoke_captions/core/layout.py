"""Group timed words into caption lines.

The same rules are mirrored in static/js/layout.js for the live preview;
keep the two in sync.
"""

from dataclasses import dataclass

from .style import Style

SENTENCE_END = (".", "?", "!", "…")
TRAILING_QUOTES = "\"'”’)]"


# Short connectors / fillers that usually stay small and white in emphasis captions.
EMPHASIS_STOPWORDS = frozenset({
    "a", "an", "the", "and", "or", "but", "of", "to", "in", "on", "at", "for", "from",
    "with", "by", "as", "is", "are", "was", "were", "be", "been", "am", "do", "does",
    "did", "have", "has", "had", "i", "you", "he", "she", "we", "they", "it", "my",
    "your", "his", "her", "our", "their", "this", "that", "these", "those", "me", "him",
    "them", "so", "if", "then", "than", "too", "very", "just", "not", "no", "yes",
    "oh", "uh", "um", "like", "about",
    "aur", "hai", "ho", "kya", "ke", "ki", "ka", "ko", "se", "mein", "main", "ye",
    "yeh", "woh", "wo", "nahi", "nahin", "toh", "to", "bhi", "ek", "ya", "par",
})


@dataclass
class Word:
    text: str
    start: float
    end: float
    break_after: bool = False
    emphasis: bool = False
    font_size: int | None = None
    line_scale: int | None = None
    prob: float | None = None

    @classmethod
    def from_dict(cls, data: dict) -> "Word":
        text = str(data.get("text", data.get("word", ""))).strip()
        start = float(data.get("start", 0))
        end = float(data.get("end", start))
        prob = data.get("prob")
        raw_fs = data.get("font_size")
        font_size = None
        if raw_fs is not None and raw_fs != "":
            try:
                font_size = max(4, min(400, int(round(float(raw_fs)))))
            except (TypeError, ValueError):
                font_size = None
        raw_ls = data.get("line_scale")
        line_scale = None
        if raw_ls is not None and raw_ls != "":
            try:
                line_scale = max(50, min(250, int(round(float(raw_ls)))))
            except (TypeError, ValueError):
                line_scale = None
            if line_scale == 100:
                line_scale = None
        return cls(
            text=text,
            start=start,
            end=max(start, end),
            break_after=bool(data.get("break_after", False)),
            emphasis=bool(data.get("emphasis", False)),
            font_size=font_size,
            line_scale=line_scale,
            prob=float(prob) if prob is not None else None,
        )

    def to_dict(self) -> dict:
        data = {"text": self.text, "start": round(self.start, 3), "end": round(self.end, 3)}
        if self.break_after:
            data["break_after"] = True
        if self.emphasis:
            data["emphasis"] = True
        if self.font_size is not None:
            data["font_size"] = self.font_size
        if self.line_scale is not None and self.line_scale != 100:
            data["line_scale"] = self.line_scale
        if self.prob is not None:
            data["prob"] = round(self.prob, 3)
        return data


def _bare(text: str) -> str:
    return text.lower().strip(".,!?;:'\"“”‘’…-—–")


def is_stopword(text: str) -> bool:
    bare = _bare(text)
    return not bare or bare in EMPHASIS_STOPWORDS or len(bare) <= 1


def auto_emphasize(words: list[Word], *, force: bool = False) -> bool:
    """Mark impact words for emphasis captions. Returns True if anything changed.

    Skips when some words are already marked, unless force=True.
    """
    if not words:
        return False
    if not force and any(w.emphasis for w in words):
        return False

    candidates = [i for i, w in enumerate(words) if not is_stopword(w.text)]
    chosen: set[int] = set()
    if not candidates:
        chosen = {i for i in range(len(words)) if i % 2 == 1} or {len(words) - 1}
    elif len(candidates) > max(1, len(words) * 0.55):
        ranked = sorted(candidates, key=lambda i: (len(_bare(words[i].text)), len(words[i].text)), reverse=True)
        chosen = set(ranked[: max(1, (len(words) + 1) // 2)])
    else:
        chosen = set(candidates)

    changed = False
    for i, word in enumerate(words):
        want = i in chosen
        if word.emphasis != want:
            word.emphasis = want
            changed = True
    return changed


@dataclass
class Line:
    words: list[Word]
    start: float
    end: float


def parse_words(raw: list[dict]) -> list[Word]:
    words = [Word.from_dict(w) for w in raw]
    words = [w for w in words if w.text]
    words.sort(key=lambda w: w.start)
    return words


def ends_sentence(text: str) -> bool:
    return text.rstrip(TRAILING_QUOTES).endswith(SENTENCE_END)


def pack_stack_rows(words: list[Word], style: Style) -> list[list[Word]]:
    """Split a timed phrase into vertical rows for stacked emphasis layout.

    When stack_layout is off, returns a single row with all words (flat line).
    With stack_hero, impact words sit alone on their own row.
    """
    if not words:
        return []
    if not style.stack_layout:
        return [list(words)]

    max_per = max(1, style.stack_words)
    rows: list[list[Word]] = []
    current: list[Word] = []
    for word in words:
        if style.stack_hero and word.emphasis:
            if current:
                rows.append(current)
                current = []
            rows.append([word])
            continue
        current.append(word)
        if len(current) >= max_per:
            rows.append(current)
            current = []
    if current:
        rows.append(current)
    return rows


def build_lines(words: list[Word], style: Style) -> list[Line]:
    groups: list[list[Word]] = []
    current: list[Word] = []

    def line_chars(ws: list[Word]) -> int:
        return len(" ".join(w.text for w in ws))

    for i, word in enumerate(words):
        if current and style.max_chars > 0 and line_chars(current) + 1 + len(word.text) > style.max_chars:
            groups.append(current)
            current = []
        current.append(word)

        nxt = words[i + 1] if i + 1 < len(words) else None
        should_break = (
            len(current) >= style.max_words
            or word.break_after
            or (style.sentence_break and ends_sentence(word.text))
            or (nxt is not None and style.pause_break > 0 and nxt.start - word.end >= style.pause_break)
        )
        if should_break:
            groups.append(current)
            current = []
    if current:
        groups.append(current)

    lines: list[Line] = []
    for idx, group in enumerate(groups):
        end = group[-1].end
        if style.line_hold > 0:
            next_start = groups[idx + 1][0].start if idx + 1 < len(groups) else None
            end += style.line_hold
            if next_start is not None:
                end = min(end, next_start)
        lines.append(Line(words=group, start=group[0].start, end=max(end, group[-1].end)))
    return lines
