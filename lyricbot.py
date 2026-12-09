#!/usr/bin/env python3
"""
lyricbot.tistory.com 에서 노래 제목으로 검색해 가사만 뽑아주는 스크립트.

블로그 형식(한 줄 = 3줄 묶음):
    일본어 원문
    한글 발음
    한국어 번역

사용 예:
    python lyricbot.py "LOSER"                    # 일본어 원문만 (기본)
    python lyricbot.py "MASCARA" --part ko        # 번역만
    python lyricbot.py "MASCARA" --part all       # 원문/발음/번역 전부
    python lyricbot.py "LOSER" --first -o loser.txt
    python lyricbot.py --url https://lyricbot.tistory.com/117
    python lyricbot.py --id 454 --part pron

필요 패키지: pip install requests beautifulsoup4
"""
import argparse
import difflib
import re
import sys
import time
import unicodedata
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup, NavigableString, Tag

BLOG = "https://lyricbot.tistory.com"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9,ja;q=0.8",
}

# 티스토리 스킨별 본문 컨테이너 후보
CONTENT_SELECTORS = [
    "div.tt_article_useless_p_margin",
    "div.contents_style",
    "div.entry-content",
    "div#article-view",
    "div.article-view",
    "div.article_view",
    "article",
]

HANGUL = re.compile(r"[가-힣ᄀ-ᇿ㄰-㆏]")
JAPANESE = re.compile(r"[぀-ヿ一-鿿ｦ-ﾟ]")
BLOCK_TAGS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "pre"}
SKIP_TAGS = {"script", "style", "iframe", "figure", "noscript", "button", "form"}

session = requests.Session()
session.headers.update(HEADERS)


def get(url):
    r = session.get(url, timeout=15)
    r.raise_for_status()
    r.encoding = r.encoding or "utf-8"
    time.sleep(0.5)  # 서버 부담 줄이기
    return r.text


def norm(s):
    s = unicodedata.normalize("NFKC", s).lower()
    return re.sub(r"[\s\-_·・'\"“”‘’()\[\]（）「」『』]", "", s)


# ---------------------------------------------------------------- 검색
def search(query, pages=2):
    """블로그 검색 페이지에서 (글번호, 제목) 후보를 모은다."""
    found = {}
    for page in range(1, pages + 1):
        url = f"{BLOG}/search/{quote(query)}?page={page}"
        try:
            html = get(url)
        except requests.HTTPError:
            break
        soup = BeautifulSoup(html, "html.parser")
        before = len(found)
        # 검색 결과 영역만 본다 (사이드바의 최근글/인기글 제외)
        for a in soup.select("div.post-item a[href]"):
            m = re.match(rf"^(?:{re.escape(BLOG)})?/(\d+)(?:[?#].*)?$", a["href"])
            title_el = a.select_one("span.title")  # 본문 미리보기는 제외
            if m and title_el:
                found[int(m.group(1))] = " ".join(title_el.get_text(" ", strip=True).split())
        if len(found) == before:
            break
    return list(found.items())


def rank(query, results):
    q = norm(query)

    def score(item):
        t = norm(item[1])
        song = norm(item[1].split(" - ", 1)[-1])
        s = difflib.SequenceMatcher(None, q, song).ratio()
        if q == song:
            s += 2
        elif q in t:
            s += 1
        return s

    return sorted(results, key=score, reverse=True)


# ---------------------------------------------------------------- 본문 파싱
def find_content(soup):
    for sel in CONTENT_SELECTORS:
        el = soup.select_one(sel)
        if el and JAPANESE.search(el.get_text()):
            return el
    # 폴백: <p> 가 가장 많은 div
    best = max(soup.find_all("div"), key=lambda d: len(d.find_all("p", recursive=False)), default=None)
    return best


def iter_lines(el):
    """블록 요소/br 기준으로 줄을 뽑는다. 빈 줄은 '' 로 넘겨 연 구분에 쓴다."""
    buf = []

    def flush():
        line = "".join(buf).replace("\xa0", " ").strip()
        buf.clear()
        return line

    def walk(node):
        for child in node.children:
            if isinstance(child, NavigableString):
                buf.append(str(child))
            elif isinstance(child, Tag):
                if child.name in SKIP_TAGS:
                    continue
                if child.name == "br":
                    yield flush()
                elif child.name in BLOCK_TAGS:
                    # 태그 사이의 공백/개행은 빈 줄로 치지 않는다
                    if "".join(buf).strip():
                        yield flush()
                    buf.clear()
                    yield from walk(child)
                    yield flush()
                else:
                    yield from walk(child)

    yield from walk(el)
    if buf:
        yield flush()


def to_blocks(lines):
    blocks, cur = [], []
    for ln in lines:
        if ln:
            cur.append(ln)
        elif cur:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)
    return blocks


def split_units(block):
    """블록을 (원문, 발음, 번역) 묶음으로 나눈다."""
    if len(block) % 3 == 0 and all(not HANGUL.search(block[i]) for i in range(0, len(block), 3)):
        return [tuple(block[i:i + 3]) for i in range(0, len(block), 3)]
    # 폴백: 한글이 없는 줄(일본어/영어)이 나오면 새 묶음 시작
    units, cur = [], None
    for ln in block:
        if not HANGUL.search(ln):
            if cur:
                units.append(cur)
            cur = [ln]
        elif cur is not None:
            cur.append(ln)
    if cur:
        units.append(cur)
    return [tuple((u + ["", ""])[:3]) for u in units]


def parse_post(html):
    soup = BeautifulSoup(html, "html.parser")
    # 첫 번째 h1 은 블로그 이름이라 og:title 을 우선한다
    og = soup.find("meta", property="og:title")
    title_el = soup.find("title")
    title = og["content"] if og else title_el.get_text(" ", strip=True) if title_el else ""
    content = find_content(soup)
    if content is None:
        raise RuntimeError("본문을 찾지 못했습니다.")
    lines = list(iter_lines(content))
    # 가사 시작 = 일본어(가나/한자)가 처음 나오는 줄
    start = next((i for i, l in enumerate(lines) if JAPANESE.search(l)), None)
    if start is None:
        raise RuntimeError("일본어 가사를 찾지 못했습니다.")
    # 앞에 영어 한 줄로 시작하는 가사도 있으니 같은 블록 처음까지 되돌린다
    while start > 0 and lines[start - 1]:
        start -= 1
    stanzas = []
    for block in to_blocks(lines[start:]):
        units = split_units(block)
        if units:
            stanzas.append(units)
    return title, stanzas


# ---------------------------------------------------------------- 출력
def render(stanzas, part):
    idx = {"jp": 0, "pron": 1, "ko": 2}
    out = []
    for units in stanzas:
        for u in units:
            if part == "all":
                out.extend(x for x in u if x)
                out.append("")
            else:
                line = u[idx[part]]
                if line:
                    out.append(line)
        if part != "all":
            out.append("")
    return "\n".join(out).strip() + "\n"


def main():
    ap = argparse.ArgumentParser(description="lyricbot.tistory.com 가사 추출기")
    ap.add_argument("title", nargs="?", help="노래 제목 (가수명 포함 가능)")
    ap.add_argument("--url", help="글 주소를 직접 지정")
    ap.add_argument("--id", type=int, help="글 번호를 직접 지정 (예: 117)")
    ap.add_argument("--part", choices=["jp", "pron", "ko", "all"], default="jp",
                    help="jp=일본어 원문(기본), pron=한글 발음, ko=번역, all=전부")
    ap.add_argument("--first", action="store_true", help="후보가 여럿이면 1순위 자동 선택")
    ap.add_argument("-o", "--output", help="파일로 저장")
    args = ap.parse_args()

    if args.url:
        url = args.url
    elif args.id:
        url = f"{BLOG}/{args.id}"
    elif args.title:
        results = rank(args.title, search(args.title))
        if not results:
            sys.exit(f"'{args.title}' 검색 결과가 없습니다. 가수명/일본어 제목으로도 시도해 보세요.")
        if args.first or len(results) == 1:
            pid = results[0][0]
        else:
            for n, (pid, t) in enumerate(results[:10], 1):
                print(f"[{n}] {t}  ({BLOG}/{pid})", file=sys.stderr)
            sel = input("번호 선택 (Enter=1): ").strip() or "1"
            pid = results[int(sel) - 1][0]
        url = f"{BLOG}/{pid}"
    else:
        ap.error("노래 제목, --url, --id 중 하나는 필요합니다.")

    title, stanzas = parse_post(get(url))
    text = render(stanzas, args.part)
    print(f"# {title}\n# {url}", file=sys.stderr)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"저장: {args.output}", file=sys.stderr)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()