# Qwen3-TTS 12Hz 1.7B Base + Studio — RunPod 즉시 기동용 전용 이미지
#
#   · 베이스: runpod/pytorch (torch 2.4.0 / py3.11 / cuda 12.4.1) — 기존 부팅 스크립트와 같은 조합
#   · 모델(Qwen/Qwen3-TTS-12Hz-1.7B-Base, 4.5GB)을 빌드 시점에 이미지 안에 저장 → Pod 기동 시 다운로드 0
#   · 앱은 /app/app.py. RunPod 이 /workspace 를 마운트해도 충돌하지 않는다.
#   · 기동: 이미지 기본 CMD(python3 -u /app/app.py)가 바로 실행 → dockerArgs 없이 7860 서비스
FROM runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/hf \
    GRADIO_ANALYTICS_ENABLED=False \
    PORT=7860 \
    QWEN_MODEL=Qwen/Qwen3-TTS-12Hz-1.7B-Base \
    TTS_LANG=Korean

# 참조 음성(mp3) 디코딩과 torchaudio/sox 백엔드용 시스템 패키지
# apt 미러 동기화 중 일시 오류(예: "File has unexpected size ... Mirror sync in progress?")를 견디도록 재시도한다.
RUN set -e; \
    for i in 1 2 3 4 5; do \
        if apt-get update -o Acquire::Retries=5; then break; fi; \
        if [ "$i" = "5" ]; then echo "apt-get update 5회 모두 실패"; exit 1; fi; \
        echo "apt-get update 재시도 $i"; \
        sleep 15; \
    done; \
    apt-get install -y --no-install-recommends \
        ffmpeg libsndfile1 sox libsox-fmt-all ca-certificates curl; \
    rm -rf /var/lib/apt/lists/*

# qwen-tts 는 transformers==4.57.3, accelerate==1.12.0, librosa, torchaudio 등을 함께 설치한다.
# torch/torchaudio 는 베이스 이미지의 2.4.0(cu124)을 그대로 쓴다(기존 부팅 방식에서 검증된 조합).
# gradio 6.x 는 launch(show_api=...) 인자를 없앴다(app.py 가 show_api=True 를 넘긴다).
# 실제로 가동에 성공했던 5.x 로 고정하고, 아래에서 시그니처를 빌드 시점에 검증한다.
RUN pip install --no-cache-dir --retries 10 --timeout 120 qwen-tts soundfile "gradio==5.49.1" huggingface_hub \
 && python3 -c "import inspect, gradio as gr; sig = inspect.signature(gr.Blocks.launch); assert 'show_api' in sig.parameters, 'gradio %s: launch(show_api=) 없음' % gr.__version__; print('gradio', gr.__version__, 'OK')"

# 빌드 시점에 모델 4.5GB 를 이미지에 미리 저장한다.
ENV HF_HUB_DOWNLOAD_TIMEOUT=120
RUN python3 -c "from huggingface_hub import snapshot_download; p = snapshot_download('Qwen/Qwen3-TTS-12Hz-1.7B-Base', max_workers=4); print('model at', p)" \
 && du -sh /opt/hf/hub/*

COPY app.py /app/app.py
RUN python3 -m py_compile /app/app.py && echo "app.py compile OK"
WORKDIR /app

EXPOSE 7860

# runpod/pytorch 의 ENTRYPOINT(/opt/nvidia/nvidia_entrypoint.sh)가 이 CMD 를 그대로 exec 한다.
CMD ["python3", "-u", "/app/app.py"]
