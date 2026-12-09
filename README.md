# JPOP-Lyric

```
lyricbot 명령줄 실행 파일.

사용 예:
    uv run cli.py "LOSER"                    # 일본어 원문만 (기본)
    uv run cli.py "MASCARA" --part ko        # 번역만
    uv run cli.py "MASCARA" --part all       # 원문/발음/번역 전부
    uv run cli.py "LOSER" --first -o loser.txt
    uv run cli.py --url https://lyricbot.tistory.com/117
    uv run cli.py --id 454 --part pron

필요 패키지: uv add requests beautifulsoup4
```