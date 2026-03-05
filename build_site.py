#!/usr/bin/env python3
from __future__ import annotations

import html
import json
import re
import sys
from dataclasses import dataclass, asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent
ASSETS_DIR = ROOT / "assets"
ARTICLES_DIR = ROOT / "articles"
DATA_DIR = ROOT / "data"

SOURCE_DIRS = {
    "en": PROJECT_ROOT / "bullying0305" / "download",
    "zh": PROJECT_ROOT / "bullying0305" / "未成年人网络欺凌",
}

LANG_LABEL = {"en": "English Journals", "zh": "中文期刊"}
DEFAULT_AUTHOR = {"en": "Not automatically identified", "zh": "未自动识别"}
DEFAULT_AFFILIATION = {"en": "Not automatically identified", "zh": "未自动识别"}
DEFAULT_JOURNAL = {"en": "Journal not automatically identified", "zh": "期刊名称未自动识别"}
DEFAULT_ABSTRACT = {"en": "No abstract extracted automatically.", "zh": "未自动提取到摘要。"}

AFFILIATION_HINTS = (
    "university",
    "college",
    "school of",
    "institute",
    "department",
    "laboratory",
    "center",
    "hospital",
    "academy",
    "大学",
    "学院",
    "研究所",
    "研究院",
    "中心",
    "医院",
    "法院",
    "检察院",
    "系",
)

JOURNAL_HINTS_EN = (
    "journal",
    "proceedings",
    "transactions",
)

JOURNAL_HINTS_ZH = ("期刊", "学报", "杂志", "论坛", "社会科学", "法学", "教育", "检察", "司法")

ABSTRACT_PATTERNS_ZH = (
    r"(?:摘\s*要)\s*[:：]?\s*(.{80,2600}?)(?:关键词|关键字|引言|一[、.]|Abstract)",
    r"(?:内容提要)\s*[:：]?\s*(.{80,2600}?)(?:关键词|关键字|引言|一[、.]|Abstract)",
)

ABSTRACT_PATTERNS_EN = (
    r"\bAbstract\b\s*[:\-]?\s*(.{120,3200}?)(?:\bKeywords?\b|\bIntroduction\b|\bBackground\b|\bMethods?\b|\n1[\.\s])",
    r"\bA\s*B\s*S\s*T\s*R\s*A\s*C\s*T\b\s*(.{120,3200}?)(?:\bKeywords?\b|\bIntroduction\b|\n1[\.\s])",
)

NOISY_TITLE_PREFIX = (
    "doi",
    "http",
    "www.",
    "available online",
    "all rights reserved",
    "copyright",
    "preprint",
)

NOISY_AUTHOR_TOKENS = (
    "journal",
    "reprints",
    "permissions",
    "copyright",
    "doi",
    "abstract",
    "keywords",
    "available online",
    "article info",
)


@dataclass
class ArticleRecord:
    slug: str
    lang: str
    title: str
    authors: str
    affiliation: str
    journal: str
    abstract: str
    source_pdf: str
    rel_html: str
    engine: str
    pages: int


def normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def normalize_line(text: str) -> str:
    cleaned = text.replace("\u00a0", " ").replace("\u3000", " ")
    return normalize_space(cleaned)


def strip_suffix_dup(stem: str) -> str:
    return re.sub(r"\s*\(\d+\)$", "", stem).strip()


def parse_title_author_from_filename(pdf_path: Path, lang: str) -> tuple[str, str]:
    stem = strip_suffix_dup(pdf_path.stem)
    if lang == "zh" and "_" in stem:
        title_part, author_part = stem.rsplit("_", 1)
        title_guess = normalize_space(title_part.replace("__", " "))
        author_guess = normalize_space(author_part)
        return title_guess, author_guess
    return normalize_space(stem.replace("_", " ")), ""


def looks_like_valid_title(text: str, file_stem: str) -> bool:
    if len(text) < 8:
        return False
    lower = text.lower()
    if lower in {"untitled", "none"}:
        return False
    if lower == file_stem.lower():
        return False
    if re.search(r"\(\d{4}\)\s*\d", text) and len(text.split()) < 10:
        return False
    return not any(lower.startswith(prefix) for prefix in NOISY_TITLE_PREFIX)


def fallback_title_from_lines(lines: list[str], lang: str, file_stem: str) -> str:
    if lang == "en":
        keyword_idx = -1
        for idx, line in enumerate(lines[:100]):
            if re.search(r"\bkeywords?\b", line, flags=re.IGNORECASE):
                keyword_idx = idx
                break
        if keyword_idx >= 0:
            picked: list[str] = []
            for line in lines[keyword_idx + 1 : keyword_idx + 20]:
                lower = line.lower()
                if re.search(
                    r"received|accepted|published|copyright|doi|introduction|author",
                    lower,
                ):
                    continue
                if not re.match(r"^[A-Z][A-Za-z0-9,\-:;()'&\s]+$", line):
                    if picked:
                        break
                    continue
                if len(line) < 12 or len(line) > 120:
                    continue
                if re.search(r"\d{4}", line) and not picked:
                    continue
                picked.append(line)
                if len(picked) >= 3:
                    break
            if picked:
                return normalize_space(" ".join(picked))

    for line in lines:
        lower = line.lower()
        if len(line) < 8:
            continue
        if lower in {"abstract", "摘要"}:
            continue
        if any(lower.startswith(prefix) for prefix in NOISY_TITLE_PREFIX):
            continue
        if re.search(r"received:|accepted:|published online|keywords", lower):
            continue
        if re.search(r"\(\d{4}\)\s*\d{1,5}", line):
            continue
        if re.search(r"\bdoi\b", lower):
            continue
        if lang == "en" and re.fullmatch(r"[A-Z0-9\s,\-.:;]{6,}", line):
            continue
        if lang == "en" and line.endswith(".") and len(line.split()) > 12:
            continue
        return line
    return normalize_space(file_stem.replace("_", " "))


def safe_text_block(text: str) -> str:
    clean = text.replace("\r", "\n")
    clean = re.sub(r"\n{3,}", "\n\n", clean)
    return clean


def extract_abstract(text: str, lang: str) -> str:
    src = safe_text_block(text)
    patterns = ABSTRACT_PATTERNS_ZH if lang == "zh" else ABSTRACT_PATTERNS_EN
    for pattern in patterns:
        match = re.search(pattern, src, flags=re.IGNORECASE | re.DOTALL)
        if not match:
            continue
        extracted = normalize_space(match.group(1))
        extracted = re.sub(
            r"(?:Keywords?|关键词|关键字)\s*[:：].*$",
            "",
            extracted,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if len(extracted) >= 40:
            return extracted[:1400]
    return ""


def split_authors(author_text: str) -> str:
    text = normalize_space(author_text)
    if not text:
        return ""
    text = re.sub(r"\s*\b(and|&)\b\s*", ", ", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*[;|/]\s*", ", ", text)
    text = re.sub(r"\s*,\s*", ", ", text).strip(", ")
    return text


def extract_authors(lines: list[str], metadata_author: str, title: str, lang: str, filename_author: str) -> str:
    meta = split_authors(metadata_author)
    if meta:
        return meta
    if filename_author:
        return filename_author

    title_idx = 0
    title_norm = title.lower()
    for idx, line in enumerate(lines[:25]):
        if line.lower() == title_norm or title_norm in line.lower():
            title_idx = idx
            break

    abstract_idx = len(lines)
    for idx, line in enumerate(lines[:120]):
        if re.search(r"\babstract\b|摘要", line, flags=re.IGNORECASE):
            abstract_idx = idx
            break

    if lang == "en":
        credential_lines: list[str] = []
        for line in lines[max(0, title_idx - 2) : min(abstract_idx, title_idx + 25)]:
            if re.search(r"(PhD|MD|MSc|MA|MS|Dr\.?)\d*", line):
                credential_lines.append(line)
                if len(credential_lines) >= 2:
                    break
        if credential_lines:
            merged = " ".join(credential_lines)
            merged = re.sub(r"(PhD|MD|MSc|MA|MS|Dr\.?)\d*", "", merged)
            merged = re.sub(r"[0-9†‡*]+", "", merged)
            merged = re.sub(r"\band\b", ", ", merged, flags=re.IGNORECASE)
            merged = re.sub(r"\s*,\s*", ", ", merged)
            merged = re.sub(r"(,\s*){2,}", ", ", merged)
            merged = normalize_space(merged).strip(", ")
            if merged:
                return merged

    candidates: list[str] = []
    title_tokens = set(re.findall(r"[A-Za-z\u4e00-\u9fff]+", title.lower()))
    for line in lines[title_idx + 1 : min(abstract_idx, title_idx + 12)]:
        lower = line.lower()
        if any(key in lower for key in ("abstract", "摘要", "article info", "关键词", "keywords")):
            break
        if any(token in lower for token in NOISY_AUTHOR_TOKENS):
            continue
        if any(hint in lower for hint in AFFILIATION_HINTS):
            continue
        if len(line) > 120 or len(line) < 2:
            continue
        if re.search(r"\d{4}", line):
            continue
        if re.search(r"@|https?://|doi", lower):
            continue
        if title_tokens:
            line_tokens = set(re.findall(r"[A-Za-z\u4e00-\u9fff]+", lower))
            if line_tokens and len(line_tokens & title_tokens) / max(1, len(line_tokens)) > 0.7:
                continue
        candidates.append(line)

    if candidates:
        return " ; ".join(candidates[:2])
    return DEFAULT_AUTHOR[lang]


def extract_affiliation(lines: list[str], lang: str) -> str:
    affs: list[str] = []
    for line in lines[:80]:
        lower = line.lower()
        if len(line) < 8:
            continue
        if any(token in lower for token in AFFILIATION_HINTS):
            if lang == "en" and len(line.split()) > 28:
                continue
            if lang == "en" and not re.search(
                r"(university|college|institute|department|hospital|school of|center)",
                lower,
            ):
                continue
            if line not in affs:
                affs.append(line)
        if len(affs) >= 3:
            break
    return " ; ".join(affs) if affs else DEFAULT_AFFILIATION[lang]


def extract_journal(lines: list[str], metadata_subject: str, lang: str, title: str) -> str:
    subject = normalize_space(metadata_subject)
    if (
        len(subject) > 3
        and len(subject) < 160
        and subject.lower() != title.lower()
        and not subject.lower().startswith("doi")
    ):
        return subject

    hints = JOURNAL_HINTS_ZH if lang == "zh" else JOURNAL_HINTS_EN
    for line in lines[:100]:
        lower = line.lower()
        if line.lower() == title.lower():
            continue
        if len(line) < 5 or len(line) > 180:
            continue
        if any(keyword in lower for keyword in hints):
            if not re.search(r"doi|http|copyright", lower):
                return line

    if lang == "en":
        for line in lines[:100]:
            lower = line.lower()
            if line.lower() == title.lower():
                continue
            if "doi" in lower:
                continue
            if len(line) > 150:
                continue
            if re.search(r"\(\d{4}\)", line) and re.search(r"\d", line):
                return line

    return DEFAULT_JOURNAL[lang]


def extract_frontmatter(pdf_path: Path, lang: str) -> tuple[str, str, str, str, str]:
    try:
        import fitz  # type: ignore
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("PyMuPDF (fitz) is required to build this site.") from exc

    file_title_guess, filename_author = parse_title_author_from_filename(pdf_path, lang)
    with fitz.open(str(pdf_path)) as doc:  # type: ignore[name-defined]
        metadata = doc.metadata or {}
        max_pages = min(3, doc.page_count)
        raw_text = "\n".join(doc[idx].get_text("text") for idx in range(max_pages))

    lines = [normalize_line(line) for line in raw_text.splitlines() if normalize_line(line)]
    meta_title = normalize_space(str(metadata.get("title", "")))
    title = meta_title if looks_like_valid_title(meta_title, pdf_path.stem) else ""
    if not title:
        if lang == "zh" and file_title_guess:
            title = file_title_guess
        else:
            title = fallback_title_from_lines(lines, lang, pdf_path.stem)

    abstract = extract_abstract(raw_text, lang)
    if not abstract:
        abstract = DEFAULT_ABSTRACT[lang]

    authors = extract_authors(
        lines,
        str(metadata.get("author", "")),
        title=title,
        lang=lang,
        filename_author=filename_author,
    )
    affiliation = extract_affiliation(lines, lang)
    journal = extract_journal(lines, str(metadata.get("subject", "")), lang, title)

    return title, authors, affiliation, journal, abstract


def extract_page_contents(raw_html: str) -> list[str]:
    section_pattern = re.compile(
        r'<section class="page">\s*<h2>.*?</h2>\s*<div class="content">(.*?)</div>\s*</section>',
        flags=re.DOTALL,
    )
    matches = section_pattern.findall(raw_html)
    if not matches:
        body_match = re.search(r"<body>(.*?)</body>", raw_html, flags=re.DOTALL | re.IGNORECASE)
        if body_match:
            return [body_match.group(1)]
        return [raw_html]

    cleaned: list[str] = []
    for content in matches:
        without_image = re.sub(
            r'<figure class="image-block".*?</figure>',
            "",
            content,
            flags=re.DOTALL | re.IGNORECASE,
        )
        cleaned.append(without_image.strip())
    return cleaned


def render_article_html(record: ArticleRecord, page_contents: list[str]) -> str:
    title_esc = html.escape(record.title)
    authors_esc = html.escape(record.authors)
    affiliation_esc = html.escape(record.affiliation)
    journal_esc = html.escape(record.journal)
    abstract_esc = html.escape(record.abstract)
    lang_class = "lang-zh" if record.lang == "zh" else "lang-en"
    lang_label = LANG_LABEL[record.lang]
    abstract_title = "摘要" if record.lang == "zh" else "Abstract"
    source_label = "来源 PDF" if record.lang == "zh" else "Source PDF"
    page_label = "第{n}页" if record.lang == "zh" else "Page {n}"

    section_html = []
    toc_links = []
    for idx, content in enumerate(page_contents, start=1):
        heading = page_label.format(n=idx)
        section_html.append(
            f"""
            <section class="page-card" id="page-{idx}">
              <h3>{html.escape(heading)}</h3>
              <div class="page-content">{content}</div>
            </section>
            """
        )
        toc_links.append(
            f'<a href="#page-{idx}" class="toc-link">{html.escape(heading)}</a>'
        )

    return f"""<!doctype html>
<html lang="{'zh-CN' if record.lang == 'zh' else 'en'}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{title_esc}</title>
  <meta name="description" content="{title_esc}">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Manrope:wght@400;600;800&family=Noto+Serif+SC:wght@500;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="../../assets/site.css">
</head>
<body class="article-page {lang_class}">
  <div class="bg-decor"></div>
  <header class="site-topbar">
    <a class="back-link" href="../../index.html">← {'返回目录' if record.lang == 'zh' else 'Back to Directory'}</a>
    <span class="lang-badge">{html.escape(lang_label)}</span>
  </header>
  <main class="article-shell">
    <article class="paper">
      <header class="paper-head">
        <h1>{title_esc}</h1>
        <dl class="meta-grid">
          <div><dt>{'作者' if record.lang == 'zh' else 'Authors'}</dt><dd>{authors_esc}</dd></div>
          <div><dt>{'作者单位' if record.lang == 'zh' else 'Affiliation'}</dt><dd>{affiliation_esc}</dd></div>
          <div><dt>{'期刊名称' if record.lang == 'zh' else 'Journal'}</dt><dd>{journal_esc}</dd></div>
          <div><dt>{source_label}</dt><dd>{html.escape(record.source_pdf)}</dd></div>
        </dl>
        <section class="abstract-box">
          <h2>{abstract_title}</h2>
          <p>{abstract_esc}</p>
        </section>
      </header>
      <section class="paper-layout">
        <aside class="toc-panel">
          <h2>{'页码导航' if record.lang == 'zh' else 'Page Navigation'}</h2>
          <nav class="toc-links">
            {''.join(toc_links)}
          </nav>
        </aside>
        <section class="paper-content">
          {''.join(section_html)}
        </section>
      </section>
    </article>
  </main>
  <script src="../../assets/site.js"></script>
</body>
</html>
"""


def compact_text(text: str, limit: int) -> str:
    clean = normalize_space(text)
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "…"


def render_index_html(records: list[ArticleRecord]) -> str:
    en_count = sum(1 for item in records if item.lang == "en")
    zh_count = sum(1 for item in records if item.lang == "zh")
    total_count = len(records)

    cards: list[str] = []
    for item in records:
        lang_label = LANG_LABEL[item.lang]
        abstract_title = "摘要" if item.lang == "zh" else "Abstract"
        author_label = "作者" if item.lang == "zh" else "Authors"
        affiliation_label = "作者单位" if item.lang == "zh" else "Affiliation"
        journal_label = "期刊名称" if item.lang == "zh" else "Journal"
        card_abstract = compact_text(item.abstract, 240)
        search_blob = " ".join(
            [item.title, item.authors, item.affiliation, item.journal, item.abstract]
        ).lower()
        cards.append(
            f"""
            <article class="paper-card" data-lang="{item.lang}" data-search="{html.escape(search_blob, quote=True)}">
              <div class="card-top">
                <span class="card-lang">{html.escape(lang_label)}</span>
                <span class="card-pages">{item.pages} {'页' if item.lang == 'zh' else 'pages'}</span>
              </div>
              <h2><a href="{html.escape(item.rel_html)}">{html.escape(item.title)}</a></h2>
              <p class="meta-row"><strong>{author_label}:</strong> {html.escape(compact_text(item.authors, 140))}</p>
              <p class="meta-row"><strong>{affiliation_label}:</strong> {html.escape(compact_text(item.affiliation, 180))}</p>
              <p class="meta-row"><strong>{journal_label}:</strong> {html.escape(compact_text(item.journal, 120))}</p>
              <details class="abstract-preview">
                <summary>{abstract_title}</summary>
                <p>{html.escape(card_abstract)}</p>
              </details>
              <a class="read-link" href="{html.escape(item.rel_html)}">{'阅读全文' if item.lang == 'zh' else 'Read Full Article'}</a>
            </article>
            """
        )

    data_json = json.dumps([asdict(item) for item in records], ensure_ascii=False)

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>XR Review | Bullying 0305</title>
  <meta name="description" content="XR Review Bullying 0305 paper directory (Chinese and English journals).">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Manrope:wght@400;600;800&family=Noto+Serif+SC:wght@500;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="./assets/site.css">
</head>
<body class="index-page">
  <div class="bg-decor"></div>
  <header class="hero">
    <p class="eyebrow">GitHub Pages · Static Archive</p>
    <h1>XR Review: Bullying 0305</h1>
    <p class="hero-sub">目录按语言分为中文期刊与英文期刊，展示标题、作者、作者单位、期刊名称与摘要，并可直接进入每篇 HTML 阅读。</p>
    <div class="stats">
      <span>Total <strong data-stat-total>{total_count}</strong></span>
      <span>中文 <strong data-stat-zh>{zh_count}</strong></span>
      <span>English <strong data-stat-en>{en_count}</strong></span>
    </div>
  </header>

  <section class="toolbar">
    <div class="filter-buttons">
      <button class="filter-btn active" type="button" data-filter="all">全部</button>
      <button class="filter-btn" type="button" data-filter="zh">中文期刊</button>
      <button class="filter-btn" type="button" data-filter="en">English Journals</button>
    </div>
    <label class="search-wrap">
      <span>检索</span>
      <input id="searchInput" type="search" placeholder="按标题、作者、单位、期刊或摘要搜索">
    </label>
  </section>

  <main class="card-grid" id="paperGrid">
    {''.join(cards)}
  </main>

  <template id="emptyStateTemplate">
    <section class="empty-state">
      <h2>未匹配到结果</h2>
      <p>请尝试更换关键词或切换语言分组。</p>
    </section>
  </template>

  <script id="site-data" type="application/json">{data_json}</script>
  <script src="./assets/site.js"></script>
</body>
</html>
"""


def build_articles() -> list[ArticleRecord]:
    sys.path.insert(0, str(PROJECT_ROOT))
    import convert_all_pdfs_to_html as converter  # noqa: PLC0415

    # Keep conversion output lightweight by skipping embedded base64 image blocks.
    converter.image_data_uri_from_block = lambda _raw_block: None

    all_records: list[ArticleRecord] = []
    for lang in ("zh", "en"):
        source_dir = SOURCE_DIRS[lang]
        if not source_dir.exists():
            print(f"[WARN] source dir does not exist: {source_dir}")
            continue

        target_dir = ARTICLES_DIR / lang
        target_dir.mkdir(parents=True, exist_ok=True)
        pdf_files = sorted(source_dir.glob("*.pdf"), key=lambda p: p.name.lower())
        print(f"[INFO] {lang}: found {len(pdf_files)} PDFs")

        for idx, pdf_path in enumerate(pdf_files, start=1):
            slug = f"{lang}-{idx:03d}"
            try:
                title, authors, affiliation, journal, abstract = extract_frontmatter(pdf_path, lang)
                raw_html, engine, pages, _paragraphs, _images = converter.convert_pdf_with_engine(
                    pdf_path,
                    requested_engine="fitz",
                    docling_pipeline="standard",
                )
                page_contents = extract_page_contents(raw_html)
                page_count = pages if pages is not None else len(page_contents)

                record = ArticleRecord(
                    slug=slug,
                    lang=lang,
                    title=title,
                    authors=authors,
                    affiliation=affiliation,
                    journal=journal,
                    abstract=abstract,
                    source_pdf=pdf_path.name,
                    rel_html=f"articles/{lang}/{slug}.html",
                    engine=engine,
                    pages=page_count,
                )
                article_html = render_article_html(record, page_contents)
                article_path = target_dir / f"{slug}.html"
                article_path.write_text(article_html, encoding="utf-8")
                all_records.append(record)
                print(
                    f"[OK] {lang} {idx:03d}/{len(pdf_files)} {pdf_path.name} -> {article_path.name} "
                    f"(pages: {page_count}, engine: {engine})"
                )
            except Exception as exc:  # noqa: BLE001
                print(f"[ERROR] failed on {pdf_path}: {exc}")

    return all_records


def ensure_repo_layout() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    ARTICLES_DIR.mkdir(parents=True, exist_ok=True)
    (ARTICLES_DIR / "zh").mkdir(parents=True, exist_ok=True)
    (ARTICLES_DIR / "en").mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (ROOT / ".nojekyll").write_text("", encoding="utf-8")


def write_index_and_data(records: list[ArticleRecord]) -> None:
    ordered = sorted(records, key=lambda item: (item.lang, item.title.lower()))
    index_html = render_index_html(ordered)
    (ROOT / "index.html").write_text(index_html, encoding="utf-8")
    (DATA_DIR / "articles.json").write_text(
        json.dumps([asdict(item) for item in ordered], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[INFO] wrote index with {len(ordered)} articles")


def main() -> int:
    ensure_repo_layout()
    records = build_articles()
    write_index_and_data(records)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
