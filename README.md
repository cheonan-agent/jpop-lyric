# JPOP-Lyric

노래 제목과 유튜브 주소만 넣으면, 영상 속 노래에 맞춰 뜨는 J-POP 가사 자막(SRT)을 만든다.
가사는 [lyricbot.tistory.com](https://lyricbot.tistory.com)에서 가져오고,
자막에 일본어 원문 / 한글 발음 / 한국어 번역 중 원하는 줄을 넣을 수 있다.

```
1
00:00:09,040 --> 00:00:13,200
夢で誤魔化した笑顔の裏で
유메데 고마카시타 에가오노 우라데
꿈으로 숨겨둔 웃음의 뒷면에서
```

<img src="AI_pipeline_figure.png" alt="J-POP 가사 자막 생성 AI 파이프라인을 보여주는 도식: 유튜브 영상에서 음원을 내려받고 보컬을 분리한 다음, 가사와 음성을 정렬해 SRT 자막을 만드는 흐름.">

## 빠른 시작

### 1. 준비

- [uv](https://docs.astral.sh/uv/getting-started/installation/)만 설치하면 된다. Python 3.13은 uv가 알아서 받는다.
- ffmpeg는 따로 설치하지 않아도 된다(`imageio-ffmpeg`에 들어 있는 것을 쓴다).
- GPU가 없어도 된다. CPU로 돌아간다.
- 디스크 여유 공간 6GB 정도: 패키지(PyTorch 등) 약 1.6GB, 모델 약 3.6GB.

### 2. 설치

```
git clone https://github.com/cheonan-agent/jpop-lyric.git
cd jpop-lyric
uv sync
```

명령은 모두 이 `jpop-lyric` 폴더에서 실행한다.

### 3. 자막 만들기

```
uv run align_lyrics.py "Stardom" --first
```

처음 만드는 곡이면 유튜브 주소를 물어본다. 노래 영상 주소를 붙여 넣고 Enter를 누른다.

```
가사: King Gnu - Stardom (https://lyricbot.tistory.com/332)
'King Gnu - Stardom' 에 쓸 음원이 없습니다. 유튜브 주소를 넣으면 내려받아 보컬을 분리한 뒤 진행합니다.
유튜브 주소: https://youtu.be/k7rHDHJG1jA
```

나머지는 알아서 진행된다: 영상 내려받기 → 보컬 분리 → 가사 정렬 → 자막 저장.

- `--first`: 검색 결과 중 1순위를 바로 고른다. 빼면 후보 목록이 나오고 번호를 고른다.
- 처음 실행할 때는 정렬 모델 두 개(각 약 1.8GB, `~/.cache/huggingface`)를 내려받느라 오래 걸린다.
  - `Qwen/Qwen3-ASR-0.6B`: 받아쓰기
  - `Qwen/Qwen3-ForcedAligner-0.6B`: 글자별 시간 정렬
- 정렬은 CPU 기준 226초 곡에 약 3분 걸린다. 처음 만드는 곡은 내려받기와 보컬 분리 시간이 더 든다.

### 4. 결과 보기

```
subtitles/King Gnu - Stardom/King Gnu - Stardom [k7rHDHJG1jA].srt   ← 자막
downloads/King Gnu - Stardom [k7rHDHJG1jA].mp4                       ← 영상
```

자막 파일을 영상과 같은 폴더(`downloads/`)에 복사하면 파일 이름이 같아서,
VLC·팟플레이어 같은 플레이어가 영상을 열 때 자막도 같이 불러온다.
재생 중인 플레이어 창에 `.srt` 파일을 끌어다 놓아도 된다.

같은 곡을 다시 만들 때는 주소를 묻지 않고 전에 받은 음원을 쓴다.

## 상황별 사용법

모두 `uv run align_lyrics.py "Stardom" --first` 뒤에 붙인다.

| 하고 싶은 것 | 붙일 옵션 |
|---|---|
| 원문·발음·번역 세 줄 모두 | `--all` |
| 원하는 줄만 (`jp`=원문, `pron`=발음, `ko`=번역, 기본 `jp,ko`) | `--show jp,pron` |
| 유튜브 주소를 미리 줘서 묻지 않게 | `--youtube "https://youtu.be/영상ID"` |
| 다른 영상으로 다시 만들기 | `--youtube "새 주소"` |
| 갖고 있는 보컬 음원 쓰기 | `--audio separated/htdemucs/곡/vocals.wav` |
| 앞 30초만 빨리 시험 | `--clip 0 30` |

가사를 제목 대신 다른 방법으로 줄 수도 있다.

```
uv run align_lyrics.py --id 332                                  # lyricbot 글 번호
uv run align_lyrics.py --url https://lyricbot.tistory.com/332    # lyricbot 글 주소
uv run align_lyrics.py --text lyrics.txt                         # 직접 쓴 가사 (한 줄 = 자막 한 줄)
```

### 음원을 정하는 순서

1. `--audio`나 `--youtube`로 준 것
2. `subtitles/<노래 제목>/`의 `.align.json`에 적힌, 전에 이 곡에 쓴 음원
3. 둘 다 없으면 처음 만드는 곡으로 보고 유튜브 주소를 물어본다.

유튜브 주소로 진행할 때 이미 한 단계는 다시 하지 않는다. 파일 이름 끝의 `[영상ID]`로 판단한다.

- `separated/htdemucs/…[영상ID]/vocals.wav`가 있으면 내려받기와 분리를 모두 건너뛴다(네트워크도 쓰지 않는다).
- `downloads/…[영상ID].mp4` 같은 영상만 있으면 내려받기는 건너뛰고 분리만 한다.
- 둘 다 없으면 내려받기부터 한다.

### 만들어지는 폴더

모두 git에 올리지 않는다(`.gitignore`).

| 폴더 | 내용 |
|---|---|
| `downloads/` | 내려받은 영상 `<영상 제목 [영상ID]>.mp4` |
| `separated/htdemucs/<영상 제목 [영상ID]>/` | `vocals.wav`(보컬), `no_vocals.wav`(반주) |
| `subtitles/<노래 제목>/` | `<음원 이름>.srt`(자막), `<음원 이름>.align.json`(정렬 기록) |

`<노래 제목>`은 lyricbot 글 제목(`--text`면 파일 이름)이다.
`.align.json`에는 쓴 음원(`audio`), 구간별 받아쓰기(`asr`), 줄별 시간(`lines`)이 들어 있다.
줄마다 `by`에 시간을 정한 단계가 있다: `asr`(받아쓰기), `fill`(구간 재정렬), `null`(실패).

## 문제가 생기면

- **`검색 결과가 없습니다`**: 가수명이나 일본어 제목으로 검색한다. 블로그에서 글을 찾았으면 `--id 글번호`로 준다.
- **엉뚱한 곡의 가사가 골라짐**: `--first`를 빼고 목록에서 고르거나 `--id`로 준다.
  어떤 가사를 썼는지는 맨 처음 `가사: …` 줄과 결과 폴더 이름으로 알 수 있다.
- **`유튜브 주소가 없어 멈춥니다`**: 주소를 묻는 곳에서 Enter만 눌렀다. 다시 실행해 주소를 넣거나 `--youtube`로 준다.
- **다른 영상으로 만들어 버림**: `--youtube "맞는 주소"`로 다시 실행한다. 이후에는 마지막에 쓴 음원을 쓴다.
- **`표시 0.10s 이상함`, `시간을 정하지 못함` 경고**: 랩·영어처럼 정렬하기 어려운 줄이다. [알려진 한계](#알려진-한계) 참고.

## 단계별로 따로 실행하기

`align_lyrics.py`가 아래 단계를 알아서 부르므로 보통은 따로 쓸 일이 없다.

```
유튜브 링크 ─ yt_download.py ─▶ downloads/<제목 [id]>.mp4
                                  │ separate_vocals.py (Demucs 로 보컬 분리)
                                  ▼
                  separated/htdemucs/<제목 [id]>/vocals.wav, no_vocals.wav
                                  │
노래 제목 ─ lyricbot.py (가사) ────┤ align_lyrics.py (Qwen3-ASR + Qwen3-ForcedAligner)
                                  ▼
                  subtitles/<노래 제목>/<제목 [id]>.srt, <제목 [id]>.align.json
```

### 가사만 보기 (`cli.py`)

```
uv run cli.py "LOSER"                    # 일본어 원문만 (기본)
uv run cli.py "MASCARA" --part ko        # 번역만
uv run cli.py "MASCARA" --part all       # 원문/발음/번역 전부
uv run cli.py "LOSER" --first -o loser.txt
uv run cli.py --url https://lyricbot.tistory.com/117
uv run cli.py --id 454 --part pron
```

### 영상 내려받기 (`yt_download.py`)

```
uv run yt_download.py "https://youtu.be/영상ID"
uv run yt_download.py "링크1" "링크2" -o videos
uv run yt_download.py "링크" --audio          # 소리만
```

### 보컬 분리 (`separate_vocals.py`)

```
uv run separate_vocals.py                       # downloads 폴더의 모든 파일
uv run separate_vocals.py "downloads/영상.mp4" --mp3
```

결과: `separated/htdemucs/<파일 이름>/vocals.wav` (보컬), `no_vocals.wav` (반주)

## 자막 정렬 방식

곡 전체 오디오와 가사 전체를 정렬 모델에 한 번에 넣지 않는다. 정렬 모델은 입력이 180초까지이고,
오디오에 없는 가사나 가사에 없는 노래(코러스·애드리브)가 섞이면 시간이 한 점으로 뭉쳐 버린다.
그래서 `align_lyrics.py`는 다음 순서로 정렬한다.

1. **받아쓰기**: 보컬을 조용한 지점에서 30초 안팎으로 잘라 Qwen3-ASR로 받아쓰고,
   받아쓴 텍스트를 같은 구간에 정렬해 글자마다 시간을 붙인다.
   정렬이 한 시각으로 뭉친 구간은 반으로 나눠 다시 받아쓴다.
2. **가사 맞추기**: 받아쓴 글자와 블로그 가사를 글자 단위로 맞춘다(`difflib`).
   글자의 60% 이상이 맞은 줄 가운데 시간 순서가 맞는 줄을 앵커로 삼는다.
3. **빈 줄 채우기**: 앵커 사이에 남은 줄은 앞뒤 앵커 사이의 오디오만 잘라 원문 가사로 다시 정렬한다.
   그래도 실패하면 받아쓰기에서 일부만 맞은 위치 주변으로 구간을 좁혀 한 번 더 한다.

받아쓰기에 가사를 힌트(context)로 주지 않는다. 힌트를 주면 ASR이 실제 노래 대신 가사를 그대로 옮겨 적는다.

조정값은 `align_lyrics.py` 위쪽 상수에 있다: `CHUNK_SEC`(받아쓰기 구간 길이), `MIN_CHUNK_SEC`, `ANCHOR_RATIO`, `CLUSTER_GAP`, `TAIL`, `MIN_DUR`.

### qwen_asr 0.0.6 CPU 버그 패치

`qwen_asr`의 오디오 인코더는 오디오를 8초 창으로 나눠 창 안에서만 attention 하도록 만들어졌다.
그런데 창 경계는 `flash_attention_2`에서만 쓰이고, CPU(sdpa/eager)에는 마스크가 전달되지 않는다.
그래서 60초 정도만 넘어도 정렬 결과가 전부 0초로 뭉친다.
`align_lyrics.py`의 `patch_audio_attention()`이 실행 중에 이 마스크를 넣어 준다.
설치된 패키지는 수정하지 않는다.

### 알려진 한계

- 랩처럼 빠른 구간이나 영어 구간은 정렬 모델이 글자들을 한 시각에 몰아 버리기도 한다.
  이런 줄은 자막이 0.1초만 떠서 거의 보이지 않는다. 실행 끝에 `표시 0.10s 이상함` 경고로 나온다.
- 받아쓰기도 가사와도 맞지 않는 줄은 `시간을 정하지 못함` 경고와 함께 자막에서 빠진다.
- 줄이 끝나자마자 다음 줄을 이어 붙이는 경향이 있어서, 긴 음 뒤에 오는 줄은 일찍 뜨기도 한다.
  Stardom 3~4번 줄이 약 2.8초 일찍 나온다.
- 받아쓰기가 많이 틀리는 구간은 시간이 크게 어긋날 수 있다.
  Stardom 마지막 후렴(147~155초)이 2.4~7.8초 일찍 나온다. 아래 실험 참고.

## 실험: 받아쓰기 모델 비교 (2026-12-09)

받아쓰기 모델을 Whisper로 바꾸면 나아지는지 확인한 실험이다.

### 조건

- 곡: King Gnu - Stardom (`k7rHDHJG1jA`, 226초), Demucs로 분리한 `vocals.wav`
- 장비: i5-1135G7 (4코어/8스레드), RAM 32GB, GPU 없음(CPU만 사용)
- 받아쓰기 모델만 바꾸고 나머지는 `align_lyrics.py` 그대로 썼다.
  30초 구간 분할, Qwen3-ForcedAligner 정렬, 가사 맞추기, 빈 줄 채우기가 모두 같다.
  - Qwen3-ASR-0.6B: 현재 기본값
  - Whisper large-v3, large-v3-turbo: 2026년 12월 기준 로컬에서 쓸 수 있는 최신 Whisper.
    `faster-whisper` 1.2.1, int8, `language="ja"`, `beam_size=5`, `vad_filter=True`로 돌렸다.

### 속도·메모리·받아쓰기 정확도

| 모델 | 받아쓰기 | 자막 생성 전체 | 최대 메모리 (정렬 모델 포함) | CER (블로그 가사 기준) |
|---|---|---|---|---|
| Qwen3-ASR-0.6B | 93초 | 151초 | 8.8GB | 42.0% |
| Whisper large-v3-turbo | 75초 | 137초 | 6.7GB | 37.0% |
| Whisper large-v3 | 118초 | 165초 | 7.4GB | 39.8% |

- Whisper는 받아쓴 부분의 글자 정확도가 높다.
  예를 들어 첫 줄을 Qwen은 `夢でこまかしたヘカの裏で`, Whisper는 `夢で誤魔化した笑顔の裏で`로 받아썼다.
- 하지만 Whisper는 랩·영어 구간(26~60초)을 통째로 건너뛰어서 CER 차이가 크지 않다.
- Whisper large-v3는 실제로 노래하는 158~186초 구간을 `ご視聴ありがとうございました`로 받아쓰는 환각을 보였다.

### 자막 타이밍 정확도 (유튜브 공식 자막 기준)

정답은 이 영상에 업로드된 중국어 자막(사람이 만든 38개 큐)의 시작 시각이다.
큐마다 해당하는 일본어 가사 줄을 번역 내용으로 대응시키고, **큐 첫 줄의 시작 시각 오차**를 쟀다.

| 정렬 결과 | 오차 중앙값 | 평균 오차 | 0.5초 이내 | 1초 이내 | 2초 이내 | 시간 없음 |
|---|---|---|---|---|---|---|
| 수정 전 (곡 전체를 정렬 모델에 한 번에) | 21.35초 | 28.39초 | 3% | 3% | 3% | 0 |
| **Qwen3-ASR-0.6B (현재)** | **0.42초** | **1.10초** | **53%** | **68%** | **79%** | **0** |
| Whisper large-v3-turbo | 23.73초 | 26.67초 | 13% | 24% | 26% | 5 |
| Whisper large-v3 | 0.73초 | 2.97초 | 37% | 61% | 68% | 2 |

- **Qwen3-ASR-0.6B(현재)**: 가장 정확하다. 일찍 뜨거나 늦게 뜨는 쪽으로 치우치지 않는다(오차 중앙값 -0.01초).
  크게 틀린 곳은 3~4번 큐(약 -2.8초)와 마지막 후렴 31~33번 큐(-2.4~-7.8초)다.
- **Whisper large-v3**: 앞쪽은 Qwen과 비슷하다. 다만 환각 때문에 33~36번 큐가 8~40초 틀렸다.
- **Whisper large-v3-turbo**: 건너뛴 구간이 많다. 받아쓴 글자가 실제 노래보다 적으면 정렬이 무너지는데, 그 영향으로 14번 큐부터 대부분 수십 초씩 밀렸다.

### 결론과 한계

- **결론**: 받아쓰기 모델은 Qwen3-ASR-0.6B를 유지한다.
  Whisper는 글자 정확도는 높지만, 노래를 건너뛰거나 환각을 내서 정렬 결과가 오히려 나빠진다.
- **한계**
  - 곡 하나로 한 실험이다.
  - 공식 자막이 가사 1~3줄을 한 큐로 묶고 있어서 큐 안쪽 줄의 시간은 검증하지 못했다.
  - 공식 자막 시각도 사람이 맞춘 것이라 0.x초 수준의 오차가 있을 수 있다.
  - 실험 스크립트는 저장소에 넣지 않았다.
