"""
Demucs 로 동영상/음원에서 보컬을 분리한다.

사용 예:
    uv run separate_vocals.py                          # downloads 폴더의 모든 파일
    uv run separate_vocals.py "downloads/영상.mp4"
    uv run separate_vocals.py "downloads/영상.mp4" --mp3

결과: separated/htdemucs/<파일 이름>/vocals.wav (보컬), no_vocals.wav (반주)
"""
import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

import imageio_ffmpeg
from demucs.separate import main as demucs_main

MEDIA_EXTS = {".mp4", ".mkv", ".webm", ".m4a", ".mp3", ".wav", ".flac"}


def extract_audio(src, dst):
    """동영상에서 음성만 WAV 로 뽑는다."""
    subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
         "-i", str(src), "-vn", "-ac", "2", "-ar", "44100", str(dst)],
        check=True,
    )


def separate(src, out_dir, mp3=False):
    with tempfile.TemporaryDirectory() as tmp:
        # 결과 폴더 이름이 입력 파일 이름을 따르므로 같은 이름을 쓴다
        wav = Path(tmp) / f"{src.stem}.wav"
        extract_audio(src, wav)
        opts = ["--two-stems", "vocals", "-n", "htdemucs", "-o", str(out_dir)]
        if mp3:
            opts.append("--mp3")
        demucs_main(opts + [str(wav)])


def main():
    sys.stdout.reconfigure(errors="replace")  # 콘솔에 없는 문자가 있어도 중단하지 않기

    ap = argparse.ArgumentParser(description="Demucs 보컬 분리")
    ap.add_argument("files", nargs="*", type=Path, help="입력 파일 (생략하면 downloads 폴더 전체)")
    ap.add_argument("-o", "--output-dir", type=Path, default=Path("separated"), help="저장 폴더")
    ap.add_argument("--mp3", action="store_true", help="wav 대신 mp3 로 저장")
    args = ap.parse_args()

    files = args.files or sorted(
        p for p in Path("downloads").glob("*") if p.suffix.lower() in MEDIA_EXTS
    )
    if not files:
        sys.exit("처리할 파일이 없습니다.")
    missing = [str(p) for p in files if not p.is_file()]
    if missing:
        sys.exit("파일을 찾을 수 없습니다: " + ", ".join(missing))

    for src in files:
        separate(src, args.output_dir, args.mp3)


if __name__ == "__main__":
    main()
