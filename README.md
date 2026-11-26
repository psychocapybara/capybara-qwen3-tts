# capybara-qwen3-tts

Qwen3-TTS 한국어 음성 복제를 **Pod 기동 즉시** 쓸 수 있게 만든 전용 도커 이미지입니다.

- 이미지: `ghcr.io/psychocapybara/capybara-qwen3-tts:latest` (Public)
- 베이스: `runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04` (torch 2.4.0 · Python 3.11 · CUDA 12.4.1)
- 미리 들어 있는 것
  - `qwen-tts`(transformers 4.57.3 · accelerate 1.12.0 · librosa · torchaudio 포함), `soundfile`, `gradio>=4.44`, `huggingface_hub`
  - 모델 `Qwen/Qwen3-TTS-12Hz-1.7B-Base` (약 4.5GB) — 빌드 시점에 `/opt/hf` 에 저장
  - Gradio 스튜디오 앱 `/app/app.py`
- 기동: 이미지 기본 CMD `python3 -u /app/app.py` → `0.0.0.0:7860` 에서 바로 서비스
  (Pod 생성 시 `dockerArgs` 를 비워 두면 됩니다. 부팅 스크립트·pip install·모델 다운로드 없음)

## API

| 이름 | 입력 | 출력 |
| :--- | :--- | :--- |
| `/clone_voice` | `text` (대사 한 줄) | `ref_audio` 로 음성 생성 → wav 경로 |
| `/set_ref` | `audio_file`, `ref_text_val` | 참조 음성을 `/workspace/ref_audio.mp3` 로 등록 |
| `/clone_voice_studio` | `ref_audio`, `ref_text`, `text` | 업로드한 참조 음성으로 생성 |

헬스체크는 Gradio 표준 `GET /gradio_api/info` 로 확인합니다.

## 환경변수

| 변수 | 기본값 | 설명 |
| :--- | :--- | :--- |
| `PORT` | `7860` | Gradio 포트 |
| `QWEN_MODEL` | `Qwen/Qwen3-TTS-12Hz-1.7B-Base` | 모델 ID |
| `TTS_LANG` | `Korean` | 합성 언어 |
| `WORK_DIR` | `/workspace` | 참조 음성·출력 wav 작업 폴더(없으면 생성) |
| `REF_AUDIO_PATH` | `$WORK_DIR/ref_audio.mp3` | 기본 참조 음성 경로 |
| `REF_TEXT` | (빈 값) | 참조 대사. 비어 있으면 `x_vector_only_mode` |
| `REF_AUDIO_URL` | (빈 값) | 있으면 앱이 기동 시 직접 내려받아 `REF_AUDIO_PATH` 에 저장 |

## 빌드

`.github/workflows/build.yml` 이 `main` 푸시 또는 수동 실행(`workflow_dispatch`) 시
GitHub Actions 에서 이미지를 빌드해 GHCR 에 `latest` 로 올립니다.
러너 디스크(약 14GB)로는 베이스 이미지(7.4GB) + 모델(4.5GB)을 담을 수 없어, 빌드 전에
`/usr/share/dotnet`·`/usr/local/lib/android`·`/opt/ghc`·`/opt/hostedtoolcache/CodeQL` 등을 지워
공간을 확보합니다.

```bash
gh run list -R psychocapybara/capybara-qwen3-tts
gh run watch -R psychocapybara/capybara-qwen3-tts
```

## 로컬 점검

```bash
python3 tests/test_app_smoke.py   # GPU·네트워크 없이 app.py 로직 확인
```
