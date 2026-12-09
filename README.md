# JPOP-Lyric

```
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
```