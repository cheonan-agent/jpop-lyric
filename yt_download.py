"""
yt-dlp 로 유튜브 영상을 내려받는다.

사용 예:
    uv run yt_download.py "https://youtu.be/영상ID"
    uv run yt_download.py "링크1" "링크2" -o videos
    uv run yt_download.py "링크" --audio          # 소리만

최고 화질의 영상과 음성을 받아 ffmpeg 로 합친다.
설치된 ffmpeg 가 없으면 imageio-ffmpeg 에 포함된 것을 쓴다.
"""
import argparse
import shutil
import sys

import imageio_ffmpeg
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError


def build_options(out_dir, audio_only):
    return {
        "format": "ba[ext=m4a]/ba" if audio_only else "bv*+ba/b",
        "format_sort": ["res", "ext:mp4:m4a"],  # 해상도 우선, 같으면 mp4/m4a
        "merge_output_format": "mp4/mkv",
        "ffmpeg_location": shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe(),
        "paths": {"home": out_dir},
        "outtmpl": "%(title)s [%(id)s].%(ext)s",
        "noplaylist": True,  # 재생목록이 붙은 링크도 해당 영상만
        "windowsfilenames": True,
    }


def main():
    ap = argparse.ArgumentParser(description="유튜브 영상 다운로더")
    ap.add_argument("urls", nargs="+", help="영상 링크 (여러 개 가능, 따옴표로 감싸기)")
    ap.add_argument("-o", "--output-dir", default="downloads", help="저장 폴더 (기본: downloads)")
    ap.add_argument("--audio", action="store_true", help="음성만 받기")
    args = ap.parse_args()

    try:
        with YoutubeDL(build_options(args.output_dir, args.audio)) as ydl:
            ydl.download(args.urls)
    except DownloadError:
        sys.exit(1)  # 오류 내용은 yt-dlp 가 이미 출력함


if __name__ == "__main__":
    main()
