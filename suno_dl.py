#!/usr/bin/env python3
"""Suno 곡을 MP3로 저장하는 비공식 CLI.

suno.com 웹 플레이어가 익명 청취자에게 쓰는 것과 같은 방식으로 동작한다:
  1. 곡 페이지에서 암호화된 m4a 주소를 얻는다
  2. Suno 권리 서버(/api/mango/rights)에서 게스트 복호화 키를 받는다
  3. AES-GCM으로 키/카운터를 언랩하고 AES-CTR로 오디오를 복호화한다
  4. ffmpeg로 MP3 변환한다

Suno가 암호화 스킴이나 엔드포인트를 바꾸면 동작하지 않을 수 있다.

사용:
  python3 suno_dl.py <suno 링크 또는 곡 ID> [더 많은 링크...]
  python3 suno_dl.py https://suno.com/s/CmCao2b05w9NVw14
"""

import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Optional, Tuple

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

RIGHTS_API = "https://studio-api.prod.suno.com/api/mango/rights"
FALLBACK_MEDIA = "https://d2lwuy8qc234o3.cloudfront.net/1/clip/{clip_id}.m4a"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://suno.com",
}

UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I
)
MEDIA_RE = re.compile(r"https://[^\"'\\\s]+?\.m4a")
TITLE_RE = re.compile(r'<meta property="og:title" content="([^"]*)"')


def http(url: str, data: Optional[bytes] = None, referer: Optional[str] = None) -> Tuple[bytes, str]:
    headers = dict(HEADERS)
    if referer:
        headers["Referer"] = referer
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as res:
        return res.read(), res.url


def resolve(url_or_id: str) -> Tuple[str, str, str]:
    """링크/ID를 (clip_id, 제목, 미디어 URL)로 해석한다."""
    text = url_or_id.strip()
    if UUID_RE.fullmatch(text):
        clip_id = text.lower()
        page_url = f"https://suno.com/song/{clip_id}"
    else:
        page_url = text
        clip_id = ""

    html, final_url = http(page_url, referer="https://suno.com/")
    page = html.decode("utf-8", "replace")

    if not clip_id:
        m = UUID_RE.search(final_url) or UUID_RE.search(page)
        if not m:
            raise RuntimeError(f"곡 ID를 찾지 못했습니다: {text}")
        clip_id = m.group(0).lower()

    m = TITLE_RE.search(page)
    title = m.group(1) if m else clip_id

    m = MEDIA_RE.search(page)
    media_url = m.group(0) if m else FALLBACK_MEDIA.format(clip_id=clip_id)
    return clip_id, title, media_url


def fetch_rights(clip_id: str) -> dict:
    body = json.dumps(
        {"content_params": {"content_id": clip_id, "content_type": "clip"}}
    ).encode()
    raw, _ = http(RIGHTS_API, data=body)
    rights = json.loads(raw)
    if not (rights.get("key") and rights.get("iv") and rights.get("glt")):
        raise RuntimeError("권리 서버 응답이 불완전합니다 (스킴 변경 가능성)")
    return rights


def unwrap(wrapped_b64: str, clip_id: str, user_key: bytes) -> bytes:
    w = base64.b64decode(wrapped_b64)
    nonce, ct, tag = w[:12], w[12:-16], w[-16:]
    dec = Cipher(algorithms.AES(user_key), modes.GCM(nonce, tag)).decryptor()
    dec.authenticate_additional_data(clip_id.encode())
    return dec.update(ct) + dec.finalize()


def decrypt(data: bytes, clip_id: str, rights: dict) -> bytes:
    user_key = hashlib.sha256(rights["glt"].encode()).digest()
    key = unwrap(rights["key"], clip_id, user_key)
    counter = unwrap(rights["iv"], clip_id, user_key)
    dec = Cipher(algorithms.AES(key), modes.CTR(counter)).decryptor()
    plain = dec.update(data) + dec.finalize()
    if plain[4:8] != b"ftyp":
        raise RuntimeError("복호화 실패: 오디오 헤더가 아닙니다 (스킴 변경 가능성)")
    return plain


def safe_name(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", name)
    return re.sub(r"\s+", " ", name).strip(" .")[:120] or "untitled"


def to_mp3(src: Path, dest: Path, title: str) -> bool:
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(src),
             "-codec:a", "libmp3lame", "-q:a", "0",
             "-metadata", f"title={title}", str(dest)],
            check=True,
        )
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False


def process(target: str, outdir: Path, keep_m4a: bool) -> Path:
    print(f"[..] 해석 중: {target}")
    clip_id, title, media_url = resolve(target)
    print(f"[..] 곡: {title} ({clip_id})")

    rights = fetch_rights(clip_id)
    encrypted, _ = http(media_url, referer="https://suno.com/")
    plain = decrypt(encrypted, clip_id, rights)

    base = outdir / safe_name(title)
    m4a = base.with_suffix(".m4a")
    m4a.write_bytes(plain)

    mp3 = base.with_suffix(".mp3")
    if to_mp3(m4a, mp3, title):
        if not keep_m4a:
            m4a.unlink()
        print(f"[OK] {mp3}")
        return mp3
    print(f"[OK] {m4a} (ffmpeg 없음/실패 — m4a로 저장)")
    return m4a


def main() -> int:
    ap = argparse.ArgumentParser(description="Suno 곡 비공식 MP3 다운로더")
    ap.add_argument("targets", nargs="+", help="suno.com 링크 또는 곡 ID")
    ap.add_argument("-o", "--outdir", default=".", help="저장 폴더 (기본: 현재)")
    ap.add_argument("--keep-m4a", action="store_true", help="원본 m4a도 남김")
    args = ap.parse_args()

    outdir = Path(args.outdir).expanduser().resolve()
    outdir.mkdir(parents=True, exist_ok=True)

    failures = 0
    for target in args.targets:
        try:
            process(target, outdir, args.keep_m4a)
        except Exception as e:  # noqa: BLE001 - CLI: 곡 단위로 실패 보고
            failures += 1
            print(f"[실패] {target}: {e}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
