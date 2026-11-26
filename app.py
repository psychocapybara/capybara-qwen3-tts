# -*- coding: utf-8 -*-
"""Qwen3-TTS 임시 스튜디오 (전용 이미지 기본 앱).

이 파일은 `ghcr.io/psychocapybara/capybara-qwen3-tts` 이미지의 /app/app.py 로 들어간다.
`work/claude-system/ephemeral_pod/runpod_pod.py` 의 `APP_PY_SRC` 와 같은 스펙(엔드포인트·포트)을
유지하되, 이미지 모드에서 dockerArgs 가 비어 있어도 동작하도록 다음만 보강했다.

  · 모델은 이미지 빌드 시점에 미리 받아 두므로 런타임 다운로드가 없다.
  · /workspace 가 없으면(볼륨 미마운트) 직접 만든다.
  · REF_AUDIO_URL 환경변수가 있으면 앱이 직접 참조 음성을 내려받는다
    (커스텀 이미지 모드에서는 dockerArgs 가 이 일을 했다).

API 이름은 그대로다.
  · /clone_voice        : 대사 한 줄(text) → 음성 파일 (render_shorts.py --tts-engine qwen3 호환)
  · /set_ref            : 참조 음성 등록
  · /clone_voice_studio : 참조 음성을 직접 올려 생성하는 수동 스튜디오
"""

import os
import shutil
import time
import urllib.request

import gradio as gr
import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel

MODEL_ID = os.environ.get("QWEN_MODEL", "Qwen/Qwen3-TTS-12Hz-1.7B-Base")
WORK_DIR = os.environ.get("WORK_DIR") or "/workspace"
os.makedirs(WORK_DIR, exist_ok=True)

REF_AUDIO = os.environ.get("REF_AUDIO_PATH") or os.path.join(WORK_DIR, "ref_audio.mp3")
REF_TEXT = os.environ.get("REF_TEXT", "")
LANG = os.environ.get("TTS_LANG", "Korean")
PORT = int(os.environ.get("PORT", "7860"))

# 참조 음성 URL 이 있으면 앱이 직접 받아 둔다(이미지 모드: dockerArgs 없음).
_ref_url = (os.environ.get("REF_AUDIO_URL") or "").strip()
if _ref_url and not os.path.isfile(REF_AUDIO):
    try:
        os.makedirs(os.path.dirname(REF_AUDIO) or WORK_DIR, exist_ok=True)
        urllib.request.urlretrieve(_ref_url, REF_AUDIO)
        print("[app] ref audio downloaded: " + REF_AUDIO, flush=True)
    except Exception as exc:  # noqa: BLE001 - 참조 음성은 나중에 set_ref 로 등록할 수 있다
        print("[app] ref audio download failed: " + repr(exc), flush=True)

print("[app] model loading: " + MODEL_ID, flush=True)
model = Qwen3TTSModel.from_pretrained(MODEL_ID, device_map="cuda:0", dtype=torch.bfloat16)
print("[app] model ready", flush=True)


def _synth(text, ref_audio=None, ref_text=None):
    text = (text or "").strip()
    if not text:
        raise gr.Error("생성할 대사가 비어 있습니다.")
    audio = (ref_audio or REF_AUDIO or "").strip()
    if (not audio) or (not os.path.isfile(audio)):
        raise gr.Error("참조 음성이 없습니다: " + str(audio) + " (deploy --ref-audio/--ref-audio-url 확인)")
    text_ref = (ref_text if ref_text is not None else REF_TEXT) or ""
    text_ref = text_ref.strip()
    use_xvec = not text_ref
    kwargs = dict(text=text, language=LANG, ref_audio=audio)
    if use_xvec:
        kwargs["x_vector_only_mode"] = True
    else:
        kwargs["ref_text"] = text_ref
    started = time.time()
    wavs, sr = model.generate_voice_clone(**kwargs)
    out = os.path.join(WORK_DIR, "out_" + str(int(time.time() * 1000)) + ".wav")
    sf.write(out, wavs[0], sr)
    print("[app] generated " + out + " in " + str(round(time.time() - started, 2)) + "s", flush=True)
    return out


def set_ref(audio_file, ref_text_val=""):
    global REF_AUDIO, REF_TEXT
    src = (audio_file or "").strip()
    if not src or not os.path.isfile(src):
        raise gr.Error("업로드된 참조 음성 파일이 없습니다.")
    dst = os.path.join(WORK_DIR, "ref_audio.mp3")
    os.makedirs(os.path.dirname(dst) or WORK_DIR, exist_ok=True)
    shutil.copy2(src, dst)
    REF_AUDIO = dst
    if ref_text_val and str(ref_text_val).strip():
        REF_TEXT = str(ref_text_val).strip()
    print("[app] set_ref ok: " + dst, flush=True)
    return "ok:" + dst


def clone_voice(text):
    return _synth(text)


def clone_voice_studio(ref_audio, ref_text, text):
    return _synth(text, ref_audio, ref_text)


with gr.Blocks(title="Qwen3-TTS Studio (ephemeral)") as demo:
    gr.Markdown("## Qwen3-TTS 임시 스튜디오 — 이 Pod 는 렌더링이 끝나면 자동 삭제됩니다.")
    with gr.Tab("자동(대사 한 줄)"):
        auto_text = gr.Textbox(label="생성할 대사", lines=3, value="안녕하세요. 테스트 문장입니다.")
        auto_btn = gr.Button("음성 생성", variant="primary")
        auto_out = gr.Audio(label="결과", type="filepath")
        auto_btn.click(clone_voice, [auto_text], [auto_out], api_name="clone_voice")
    with gr.Tab("참조등록"):
        r_file = gr.Audio(label="참조 음성", type="filepath")
        r_text = gr.Textbox(label="참조 대사", value="")
        r_btn = gr.Button("등록")
        r_stat = gr.Textbox(label="상태")
        r_btn.click(set_ref, [r_file, r_text], [r_stat], api_name="set_ref")
    with gr.Tab("스튜디오(참조 음성)"):
        with gr.Row():
            with gr.Column():
                ref_audio = gr.Audio(label="1. 참조 음성", type="filepath")
                ref_text = gr.Textbox(label="2. 참조 대사(정확할수록 좋음)", lines=3, value="")
                target = gr.Textbox(label="3. 생성할 대사", lines=4)
                studio_btn = gr.Button("음성 생성", variant="primary")
            with gr.Column():
                out_audio = gr.Audio(label="결과", type="filepath")
                status = gr.Textbox(label="상태")
        studio_btn.click(clone_voice_studio, [ref_audio, ref_text, target],
                         [out_audio, status], api_name="clone_voice_studio")

demo.queue().launch(
    server_name="0.0.0.0",
    server_port=PORT,
    show_api=True,
    show_error=True,
    allowed_paths=[WORK_DIR, "/workspace", "/app", "/tmp"],
)
