# suno-dl-kimi

Suno 곡을 MP3로 저장하는 비공식 CLI (로그인 불필요).

suno.com 웹 플레이어가 익명 청취자에게 사용하는 것과 동일한 방식으로 동작합니다:

1. 곡 페이지에서 암호화된 m4a 주소를 얻음
2. Suno 권리 서버(`/api/mango/rights`)에서 게스트 복호화 키를 발급받음
3. AES-GCM으로 키/카운터를 언랩하고 AES-CTR로 오디오 복호화
4. ffmpeg로 MP3 변환

> ⚠️ Suno가 엔드포인트나 암호화 스킴을 변경하면 동작하지 않을 수 있습니다.
> 다운로드한 곡의 저작권은 원작자에게 있습니다. 개인 감상용으로만 사용하세요.

## 요구 사항

- Python 3.9+
- `cryptography` 패키지: `python3 -m pip install --user cryptography`
- `ffmpeg` (없으면 복호화된 m4a로 저장됨)

## 사용법

```bash
python3 suno_dl.py "https://suno.com/s/CmCao2b05w9NVw14"     # 공유 링크
python3 suno_dl.py "https://suno.com/song/<곡 ID>"           # 곡 페이지 링크
python3 suno_dl.py "<곡 ID>"                                  # UUID 직접 입력
python3 suno_dl.py 링크1 링크2 링크3                          # 여러 곡 동시에

python3 suno_dl.py 링크 -o ~/Music        # 저장 위치 지정
python3 suno_dl.py 링크 --keep-m4a        # 원본 m4a도 함께 보존
```

파일명은 곡 제목에서 자동으로 가져옵니다 (예: `Don’t Cut It Yet.mp3`).

## 참고

복호화 방식은 오픈소스 프로젝트 [sudodownloader](https://github.com/zarigata/sudodownloader)에
문서화된 "Mango" 스킴 분석을 참고했습니다.
