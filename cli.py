#!/usr/bin/env python3
"""
lyricbot 명령줄 실행 파일.

사용 예:
    uv run cli.py "LOSER"                    # 일본어 원문만 (기본)
    uv run cli.py "MASCARA" --part ko        # 번역만
    uv run cli.py "MASCARA" --part all       # 원문/발음/번역 전부
    uv run cli.py "LOSER" --first -o loser.txt
    uv run cli.py --url https://lyricbot.tistory.com/117
    uv run cli.py --id 454 --part pron
"""
import argparse
import sys

from lyricbot import BLOG, get, parse_post, rank, render, search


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
        print("가사 출력 : ")
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
