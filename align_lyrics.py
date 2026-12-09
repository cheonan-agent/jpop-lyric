"""
Qwen3-ASR 와 Qwen3-ForcedAligner 로 보컬 음원에 가사를 정렬해 SRT 자막을 만든다.

사용 예:
    uv run align_lyrics.py "Stardom" --first                  # lyricbot 에서 가사를 받아 정렬
    uv run align_lyrics.py "Stardom" --first --all            # 원문/발음/번역을 모두 자막에
    uv run align_lyrics.py --id 332 --show jp,pron
    uv run align_lyrics.py --text lyrics.txt --audio separated/htdemucs/곡/vocals.wav
    uv run align_lyrics.py "Stardom" --first --clip 0 30      # 앞 30초만 시험
    uv run align_lyrics.py "Stardom" --first --youtube "https://youtu.be/k7rHDHJG1jA"

결과는 subtitles/<노래 제목>/ 폴더에 저장한다. 노래 제목은 lyricbot 글 제목(--text 면 파일 이름)이다.
음원은 다음 순서로 정한다.
    1. --audio 나 --youtube 로 준 것
    2. 그 폴더의 .align.json 에 적힌, 전에 이 곡에 쓴 음원
    3. 둘 다 없으면 처음 만드는 곡으로 보고 유튜브 주소를 물어본다.
유튜브 주소를 받으면 영상 내려받기(yt_download.py) → 보컬 분리(separate_vocals.py) → 정렬을 한 번에 한다.
파일 이름에 붙는 [영상ID] 로 확인해서, 이미 내려받았거나 분리해 둔 단계는 건너뛴다.

처리 순서:
    1. 보컬을 30초 안팎으로 잘라 Qwen3-ASR 로 받아쓰고, 받아쓴 글자에 정렬 시간을 붙인다.
       정렬 모델은 입력이 180초까지이고, 오디오와 텍스트가 어긋나면 시간이 한 점으로 뭉치므로
       곡 전체와 가사를 한 번에 넣지 않는다.
    2. 받아쓴 글자와 가사를 글자 단위로 맞춰, 잘 맞은 줄(앵커)의 시간을 정한다.
    3. 앵커 사이에 남은 줄은 그 사이 오디오만 잘라 원문 가사로 다시 정렬해 채운다.

결과: subtitles/<노래 제목>/<음원 이름>.srt, .align.json (받아쓰기와 줄별 시간)
"""
import argparse
import difflib
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

import soundfile as sf

from lyricbot import BLOG, get, parse_post, rank, search

ASR_MODEL = "Qwen/Qwen3-ASR-0.6B"
ALIGN_MODEL = "Qwen/Qwen3-ForcedAligner-0.6B"
LANG = "Japanese"
SR = 16000          # 두 모델의 입력 샘플링 레이트
CHUNK_SEC = 30      # 받아쓰기 구간 길이(초)
MIN_CHUNK_SEC = 8   # 정렬이 뭉친 구간을 나눠 다시 받아쓸 때 최소 길이(초)
ANCHOR_RATIO = 0.6  # 줄 글자 중 받아쓰기와 맞은 비율이 이 이상이면 앵커로 쓴다
CLUSTER_GAP = 3.0   # 한 줄 안에서 맞은 글자 사이가 이만큼(초) 벌어지면 다른 덩어리로 본다
SHOW_IDX = {"jp": 0, "pron": 1, "ko": 2}
TAIL = 0.3          # 줄이 끝난 뒤 자막을 더 보여 줄 시간(초)
MIN_DUR = 0.8       # 자막 최소 표시 시간(초)
DOWNLOADS = Path("downloads")     # yt_download.py 기본 저장 폴더
SEPARATED = Path("separated")     # separate_vocals.py 기본 저장 폴더 (그 아래 htdemucs/<파일 이름>/)
YT_ID = re.compile(r"(?:[?&]v=|youtu\.be/|/shorts/|/embed/|/live/)([\w-]{11})")


def keep(ch):
    """모델이 정렬에 쓰는 글자: 문자/숫자/아포스트로피 (qwen_asr 의 clean_token 과 같은 규칙)."""
    return unicodedata.category(ch)[0] in "LN" or ch == "'"


def clean(s):
    return "".join(c for c in unicodedata.normalize("NFKC", s) if keep(c))


# ---------------------------------------------------------------- 가사
def load_lines(args):
    """[(원문, 발음, 번역), ...] 를 돌려준다."""
    if args.text:
        rows = [l.strip() for l in args.text.read_text(encoding="utf-8").splitlines() if l.strip()]
        return args.text.stem, [(r, "", "") for r in rows]

    if args.url:
        url = args.url
    elif args.id:
        url = f"{BLOG}/{args.id}"
    elif args.title:
        results = rank(args.title, search(args.title))
        if not results:
            sys.exit(f"'{args.title}' 검색 결과가 없습니다.")
        if args.first or len(results) == 1:
            pid = results[0][0]
        else:
            for n, (pid, t) in enumerate(results[:10], 1):
                print(f"[{n}] {t}  ({BLOG}/{pid})", file=sys.stderr)
            pid = results[int(input("번호 선택 (Enter=1): ").strip() or "1") - 1][0]
        url = f"{BLOG}/{pid}"
    else:
        sys.exit("노래 제목, --url, --id, --text 중 하나는 필요합니다.")

    title, stanzas = parse_post(get(url))
    print(f"가사: {title} ({url})", file=sys.stderr)
    return title, [tuple(u) for st in stanzas for u in st]


def safe_name(s):
    """폴더 이름으로 쓸 수 없는 글자(Windows 기준)를 '_' 로 바꾼다."""
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", s).strip().rstrip(". ")
    return s or "untitled"


def previous_audio(song_dir):
    """전에 이 곡 자막을 만들 때 쓴 음원. 폴더가 없거나 음원이 지워졌으면 None."""
    logs = sorted(song_dir.glob("*.align.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for log in logs:
        audio = Path(json.loads(log.read_text(encoding="utf-8"))["audio"])
        if audio.is_file():
            print(f"전에 쓴 음원: {audio}", file=sys.stderr)
            return audio
    if logs:
        print(f"{song_dir} 에 기록된 음원이 지워졌습니다.", file=sys.stderr)
    return None


def ask_youtube(title):
    """이 곡에 쓸 음원이 없을 때 유튜브 주소를 물어본다."""
    print(f"'{title}' 에 쓸 음원이 없습니다. 유튜브 주소를 넣으면 내려받아 보컬을 분리한 뒤 진행합니다.",
          file=sys.stderr)
    try:
        url = input("유튜브 주소: ").strip()
    except EOFError:
        url = ""
    if not url:
        sys.exit("유튜브 주소가 없어 멈춥니다. (--youtube 나 --audio 로 줄 수도 있습니다)")
    return url


def youtube_id(url):
    if m := YT_ID.search(url):
        return m.group(1)
    from yt_dlp import YoutubeDL  # 모르는 형식의 링크는 yt-dlp 에 물어본다

    with YoutubeDL({"quiet": True, "noplaylist": True}) as ydl:
        return ydl.extract_info(url, download=False)["id"]


def download(url):
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError

    from yt_download import build_options

    try:
        with YoutubeDL(build_options(str(DOWNLOADS), False)) as ydl:
            info = ydl.extract_info(url, download=True)
    except DownloadError:
        sys.exit(1)  # 오류 내용은 yt-dlp 가 이미 출력함
    return Path(info["requested_downloads"][0]["filepath"])


def from_youtube(url):
    """유튜브 링크 → 보컬 wav. 이미 내려받았거나 분리해 둔 단계는 건너뛴다.

    yt_download.py 는 '제목 [영상ID].확장자' 로 저장하고 separate_vocals.py 는 그 이름으로 폴더를 만들므로,
    이름이 [영상ID] 로 끝나는 파일/폴더가 있으면 그 단계는 끝난 것으로 본다.
    ('제목 [ID].f137.mp4' 같은 합치기 전 조각이나 '.part' 는 이름이 [ID] 로 끝나지 않아 제외된다)
    """
    from separate_vocals import MEDIA_EXTS, separate

    tag = f"[{youtube_id(url)}]"
    vocals = [p for p in sorted((SEPARATED / "htdemucs").glob("*/vocals.wav")) if p.parent.name.endswith(tag)]
    if vocals:
        print(f"이미 분리됨: {vocals[0]}", file=sys.stderr)
        return vocals[0]

    have = [p for p in sorted(DOWNLOADS.glob("*")) if p.stem.endswith(tag) and p.suffix.lower() in MEDIA_EXTS]
    if have:
        src = have[0]
        print(f"이미 내려받음: {src}", file=sys.stderr)
    else:
        src = download(url)

    print(f"보컬 분리 중 (Demucs): {src}", file=sys.stderr)
    separate(src, SEPARATED)
    out = SEPARATED / "htdemucs" / src.stem / "vocals.wav"
    if not out.is_file():
        sys.exit(f"보컬 분리 결과가 없습니다: {out}")
    return out


# ---------------------------------------------------------------- 모델
def patch_audio_attention():
    """qwen_asr 0.0.6 오디오 인코더의 CPU 버그를 고친다.

    인코더는 오디오를 8초 창으로 나눠 창 안에서만 attention 하는데, 창 경계(cu_seqlens)는
    flash_attention_2 에서만 쓰이고 CPU(sdpa/eager)에는 마스크가 전달되지 않아 오디오 전체에
    attention 이 걸린다. 그러면 60초 정도만 넘어도 정렬 시간이 전부 0초로 뭉친다.
    """
    import torch
    from qwen_asr.core.transformers_backend import modeling_qwen3_asr as m

    layer = m.Qwen3ASRAudioEncoderLayer
    if getattr(layer, "_window_mask_patched", False):
        return
    orig = layer.forward

    def forward(self, hidden_states, cu_seqlens, attention_mask=None, **kwargs):
        if attention_mask is None and self.self_attn.config._attn_implementation != "flash_attention_2":
            n = hidden_states.shape[0]
            attention_mask = torch.full((1, 1, n, n), torch.finfo(hidden_states.dtype).min,
                                        dtype=hidden_states.dtype, device=hidden_states.device)
            bounds = cu_seqlens.tolist()
            for a, b in zip(bounds, bounds[1:]):
                attention_mask[..., a:b, a:b] = 0
        return orig(self, hidden_states, cu_seqlens, attention_mask=attention_mask, **kwargs)

    layer.forward = forward
    layer._window_mask_patched = True


def load_models():
    import torch
    from qwen_asr import Qwen3ASRModel, Qwen3ForcedAligner

    patch_audio_attention()
    t0 = time.time()
    kw = {"dtype": torch.float32, "device_map": "cpu"}
    asr = Qwen3ASRModel.from_pretrained(ASR_MODEL, max_inference_batch_size=1, max_new_tokens=256, **kw)
    fa = Qwen3ForcedAligner.from_pretrained(ALIGN_MODEL, **kw)
    print(f"모델 로드 {time.time() - t0:.1f}s", file=sys.stderr)
    return asr, fa


def force_align(fa, wav, text):
    """[(토큰, 시작, 끝)] (wav 기준 초)."""
    res = fa.align(audio=(wav, SR), text=text, language=LANG)[0]
    return [(it.text, float(it.start_time), float(it.end_time)) for it in res]


def collapsed(tokens):
    """정렬 실패 여부: 토큰 대부분이 같은 시작 시각으로 뭉쳤으면 실패로 본다."""
    return len(tokens) >= 4 and len({s for _, s, _ in tokens}) < len(tokens) / 4


def spread(tokens, offset):
    """토큰 시간을 글자 수로 나눠 [(글자, 시작, 끝)] 로 펼친다."""
    chars = []
    for text, s, e in tokens:
        step = (e - s) / max(len(text), 1)
        chars += [(c, offset + s + i * step, offset + s + (i + 1) * step) for i, c in enumerate(text)]
    return chars


# ---------------------------------------------------------------- 정렬
def transcribe(asr, fa, wav, log, offset=0.0, max_sec=CHUNK_SEC):
    """보컬을 조용한 지점에서 잘라 받아쓰고, 받아쓴 글자마다 시간을 붙인다. → [(글자, 시작, 끝)]"""
    from qwen_asr.inference.utils import split_audio_into_chunks

    chars = []
    for part, off in split_audio_into_chunks(wav, SR, max_chunk_sec=max_sec):
        start, dur = offset + off, len(part) / SR
        text = asr.transcribe(audio=(part, SR), language=LANG)[0].text
        tokens = force_align(fa, part, text) if clean(text) else []
        bad = collapsed(tokens)
        if bad and dur >= 2 * MIN_CHUNK_SEC:
            print(f"  {start:6.1f}s 정렬이 뭉쳐서 나눠 다시 받아씀", file=sys.stderr)
            chars += transcribe(asr, fa, part, log, start, dur / 2)
            continue
        print(f"  {start:6.1f}s +{dur:4.1f}s{' (정렬 실패)' if bad else ''} | {text}", file=sys.stderr)
        log.append({"start": round(start, 2), "dur": round(dur, 2), "text": text, "failed": bad})
        if not bad:
            chars += spread(tokens, start)
    return chars


def match_lines(texts, chars):
    """받아쓴 글자와 가사를 글자 단위로 맞춘다. → 줄마다 (시작, 끝, 맞은 비율) 또는 None"""
    want, owner = [], []
    for i, t in enumerate(texts):
        for c in clean(t):
            want.append(c.casefold())
            owner.append(i)
    got = [unicodedata.normalize("NFKC", c).casefold() for c, _, _ in chars]

    hits = [[] for _ in texts]
    for a, b, n in difflib.SequenceMatcher(None, want, got, autojunk=False).get_matching_blocks():
        for k in range(n):
            hits[owner[a + k]].append(chars[b + k])

    out = []
    for t, h in zip(texts, hits):
        if not h:
            out.append(None)
            continue
        # 줄의 글자 일부가 멀리 떨어진 곳과 맞기도 하므로 시간상 가장 큰 덩어리만 쓴다
        groups = [[h[0]]]
        for prev, cur in zip(h, h[1:]):
            if cur[1] - prev[2] > CLUSTER_GAP:
                groups.append([])
            groups[-1].append(cur)
        g = max(groups, key=len)
        out.append((g[0][1], g[-1][2], len(g) / len(clean(t))))
    return out


def pick_anchors(matched):
    """잘 맞은 줄 가운데 시간 순서가 맞는 가장 긴 줄 묶음을 앵커로 고른다. → [(시작, 끝)|None]"""
    cand = [i for i, m in enumerate(matched) if m and m[2] >= ANCHOR_RATIO and m[1] > m[0]]
    best, prev = [1] * len(cand), [-1] * len(cand)
    for b in range(len(cand)):
        for a in range(b):
            if matched[cand[a]][1] - 0.5 <= matched[cand[b]][0] and best[a] + 1 > best[b]:
                best[b], prev[b] = best[a] + 1, a
    anchors = [None] * len(matched)
    k = max(range(len(cand)), key=best.__getitem__) if cand else -1
    while k != -1:
        anchors[cand[k]] = matched[cand[k]][:2]
        k = prev[k]
    return anchors


def split_lines(texts, chars):
    """글자 단위 시간을 줄마다 (첫 글자 시작, 마지막 글자 끝) 으로 묶는다. 글자가 어긋나면 None."""
    cleaned = [clean(t) for t in texts]
    if "".join(cleaned) != "".join(c for c, _, _ in chars):
        return None
    out, pos = [], 0
    for c in cleaned:
        out.append((chars[pos][1], chars[pos + len(c) - 1][2]))
        pos += len(c)
    return out


def align_span(fa, wav, lo, hi, texts):
    """[lo, hi] 오디오에 가사 줄들을 정렬한다. → [(시작, 끝)] 또는 실패 시 None"""
    if hi - lo < 0.5:
        return None
    tokens = force_align(fa, wav[int(lo * SR):int(hi * SR)], " ".join(texts))
    if collapsed(tokens):
        return None
    got = split_lines(texts, spread(tokens, lo))
    # 모델이 잘라 준 오디오 밖의 시각을 내기도 하므로 구간 안으로 넣는다
    return got and [(min(max(s, lo), hi), min(max(e, lo), hi)) for s, e in got]


def fill_gaps(fa, wav, texts, anchors, matched):
    """앵커 사이에 남은 줄을, 앞뒤 앵커 사이 오디오에 원문 가사로 정렬해 채운다."""
    times, n, i = list(anchors), len(texts), 0
    while i < n:
        if anchors[i]:
            i += 1
            continue
        j = i
        while j < n and not anchors[j]:
            j += 1
        run = [k for k in range(i, j) if clean(texts[k])]  # 정렬할 글자가 없는 줄(예: ♪)은 뺀다
        lo = anchors[i - 1][1] if i > 0 else 0.0
        hi = anchors[j][0] if j < n else len(wav) / SR
        lines = [texts[k] for k in run]
        got = align_span(fa, wav, lo, hi, lines) if run else None
        if run and not got:
            # 구간이 너무 길면 가사 없는 노래(코러스 등)에 끌려 실패한다.
            # 받아쓰기에서 일부만 맞은 위치가 있으면 그 주변으로 좁혀 다시 한다.
            near = [matched[k] for k in run if matched[k] and lo - 1 <= matched[k][0] <= hi + 1]
            if near:
                s = max(lo, min(m[0] for m in near) - 2.0)
                e = min(hi, max(m[1] for m in near) + 2.0)
                got = align_span(fa, wav, s, e, lines)
        for k, t in zip(run, got or []):
            times[k] = t
        i = j
    return times


def finalize(times):
    """줄 사이 겹침을 막고 표시 시간을 다듬는다. [(시작, 끝)|None] → 같은 길이."""
    idx = [i for i, t in enumerate(times) if t]
    res = list(times)
    for n, i in enumerate(idx):
        s, e = times[i]
        nxt = times[idx[n + 1]][0] if n + 1 < len(idx) else float("inf")
        e = min(max(e + TAIL, s + MIN_DUR), nxt)
        res[i] = (s, max(e, s + 0.1))
    return res


# ---------------------------------------------------------------- 출력
def stamp(t):
    ms = round(t * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def write_srt(path, rows, times, show, offset):
    n = 0
    with open(path, "w", encoding="utf-8") as f:
        for row, t in zip(rows, times):
            if not t:
                continue
            body = [row[SHOW_IDX[k]] for k in show if row[SHOW_IDX[k]]]
            if not body:
                continue
            n += 1
            f.write(f"{n}\n{stamp(t[0] + offset)} --> {stamp(t[1] + offset)}\n" + "\n".join(body) + "\n\n")
    return n


def warn(rows, times):
    for i, (row, t) in enumerate(zip(rows, times), 1):
        if not t:
            print(f"  줄 {i}: 시간을 정하지 못함 → 건너뜀 ({row[0]})", file=sys.stderr)
            continue
        d = t[1] - t[0]
        if d < 0.3 or d > 10:
            print(f"  줄 {i}: 표시 {d:.2f}s 이상함 ({row[0]})", file=sys.stderr)


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")  # 콘솔에 없는 문자가 있어도 중단하지 않기
    ap = argparse.ArgumentParser(description="보컬 음원에 가사 정렬 → SRT")
    ap.add_argument("title", nargs="?", help="노래 제목 (lyricbot 검색)")
    ap.add_argument("--url", help="lyricbot 글 주소")
    ap.add_argument("--id", type=int, help="lyricbot 글 번호")
    ap.add_argument("--first", action="store_true", help="후보가 여럿이면 1순위 자동 선택")
    ap.add_argument("--text", type=Path, help="가사 텍스트 파일 (한 줄 = 자막 한 줄)")
    sources = ap.add_mutually_exclusive_group()
    sources.add_argument("--audio", type=Path,
                         help="정렬할 음원 (기본: 전에 이 곡에 쓴 음원, 없으면 유튜브 주소를 물어봄)")
    sources.add_argument("--youtube", metavar="URL",
                         help="유튜브 링크: 내려받기와 보컬 분리를 먼저 한다 (이미 한 단계는 건너뜀)")
    shows = ap.add_mutually_exclusive_group()
    shows.add_argument("--show", default="jp,ko", help="자막에 넣을 줄: jp,pron,ko 중 쉼표로 (기본 jp,ko)")
    shows.add_argument("--all", action="store_true", help="자막에 원문/발음/번역 모두 (--show jp,pron,ko 와 같음)")
    ap.add_argument("--clip", nargs=2, type=float, metavar=("START", "END"), help="이 구간(초)만 정렬 (시험용)")
    ap.add_argument("-o", "--output-dir", type=Path, default=Path("subtitles"))
    args = ap.parse_args()

    show = list(SHOW_IDX) if args.all else [k.strip() for k in args.show.split(",")]
    if bad := [k for k in show if k not in SHOW_IDX]:
        sys.exit(f"--show 값이 잘못됨: {bad}")

    title, rows = load_lines(args)
    song_dir = args.output_dir / safe_name(title)
    if args.youtube:
        audio_path = from_youtube(args.youtube)
    elif args.audio:
        audio_path = args.audio
    else:
        audio_path = previous_audio(song_dir) or from_youtube(ask_youtube(title))
    from qwen_asr.inference.utils import normalize_audio_input

    audio, sr = sf.read(audio_path, dtype="float32", always_2d=True)
    wav = normalize_audio_input((audio, sr))  # 모노 16kHz

    offset = 0.0
    if args.clip:
        offset = args.clip[0]
        wav = wav[int(args.clip[0] * SR):int(args.clip[1] * SR)]

    texts = [unicodedata.normalize("NFKC", r[0]) for r in rows]
    asr, fa = load_models()
    t0 = time.time()
    print("받아쓰기:", file=sys.stderr)
    log = []
    chars = transcribe(asr, fa, wav, log)
    matched = match_lines(texts, chars)
    anchors = pick_anchors(matched)
    raw = fill_gaps(fa, wav, texts, anchors, matched)
    n_anchor = sum(1 for t in anchors if t)
    n_fill = sum(1 for a, t in zip(anchors, raw) if t and not a)
    print(f"정렬 {time.time() - t0:.1f}s (오디오 {len(wav) / SR:.1f}s): "
          f"받아쓰기로 {n_anchor}줄, 구간 재정렬로 {n_fill}줄, 실패 {len(raw) - n_anchor - n_fill}줄",
          file=sys.stderr)
    times = finalize(raw)
    warn(rows, times)

    stem = audio_path.parent.name if audio_path.name == "vocals.wav" else audio_path.stem
    song_dir.mkdir(parents=True, exist_ok=True)
    srt = song_dir / f"{stem}.srt"
    n = write_srt(srt, rows, times, show, offset)
    for c in log:
        c["start"] = round(c["start"] + offset, 2)
    lines = [{"text": t, "start": r and round(r[0] + offset, 3), "end": r and round(r[1] + offset, 3),
              "by": "asr" if a else "fill" if r else None}
             for t, r, a in zip(texts, raw, anchors)]
    (song_dir / f"{stem}.align.json").write_text(
        json.dumps({"title": title, "audio": str(audio_path), "offset": offset, "asr": log, "lines": lines},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장: {srt} ({n}개)", file=sys.stderr)


if __name__ == "__main__":
    main()
