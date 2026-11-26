# -*- coding: utf-8 -*-
"""app.py 오프라인 스모크 테스트.

torch/gradio/qwen_tts/soundfile 을 가짜 모듈로 바꿔치기하고 app.py 를 실제로 import 해서
  · 문법·이름 오류 없이 로드되는지
  · WORK_DIR 를 만들고 그 안에서 참조 음성·출력 파일을 다루는지
  · REF_AUDIO_URL 이 있으면 직접 내려받는지
  · set_ref / clone_voice / clone_voice_studio 가 연결대로 동작하는지
  · launch() 인자(0.0.0.0, PORT)가 기존 스펙과 같은지
를 확인한다. GPU·네트워크·모델 없이 돈다.
"""
import os
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(os.path.dirname(HERE), "app.py")
FAILS = []
CLICKS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((" — " + detail) if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


class _Node:
    def __init__(self, *a, **kw):
        self.kw = kw
        self.clicks = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def click(self, fn, inputs, outputs, api_name=None):
        self.clicks.append((fn, inputs, outputs, api_name))
        CLICKS.append((fn, inputs, outputs, api_name))


class _Demo(_Node):
    def __init__(self):
        super().__init__()
        self.launch_kw = None

    def queue(self):
        return self

    def launch(self, **kw):
        self.launch_kw = kw
        return None


def install_stubs(recorder):
    gradio = types.ModuleType("gradio")

    class Error(Exception):
        pass

    gradio.Error = Error
    gradio.Blocks = lambda **kw: recorder.setdefault("demo", _Demo())
    gradio.Markdown = _Node
    gradio.Tab = _Node
    gradio.Row = _Node
    gradio.Column = _Node
    gradio.Textbox = _Node
    gradio.Button = _Node
    gradio.Audio = _Node
    sys.modules["gradio"] = gradio

    torch = types.ModuleType("torch")
    torch.bfloat16 = "bfloat16"
    sys.modules["torch"] = torch

    sf = types.ModuleType("soundfile")
    sf.write = lambda path, data, sr: open(path, "wb").write(b"RIFF")
    sys.modules["soundfile"] = sf

    class FakeModel:
        def __init__(self):
            self.calls = []

        @classmethod
        def from_pretrained(cls, model_id, **kw):
            recorder["from_pretrained"] = (model_id, kw)
            inst = cls()
            recorder["model"] = inst
            return inst

        def generate_voice_clone(self, **kw):
            self.calls.append(kw)
            return [[0.0, 0.1, 0.2]], 24000

    qwen = types.ModuleType("qwen_tts")
    qwen.Qwen3TTSModel = FakeModel
    sys.modules["qwen_tts"] = qwen


def load_app(env, workdir):
    for key in list(os.environ):
        if key in ("QWEN_MODEL", "WORK_DIR", "REF_AUDIO_PATH", "REF_TEXT", "TTS_LANG", "PORT",
                   "REF_AUDIO_URL"):
            del os.environ[key]
    os.environ.update(env)
    recorder = {}
    install_stubs(recorder)
    spec = __import__("importlib.util", fromlist=["util"]).spec_from_file_location("capy_app", APP)
    mod = __import__("importlib.util", fromlist=["util"]).module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, recorder


def main():
    work = tempfile.mkdtemp(prefix="qwen_app_test_")
    ref_url_src = os.path.join(work, "seed.mp3")
    with open(ref_url_src, "wb") as f:
        f.write(b"ID3fake")

    # 1) 기본값(REF_AUDIO_URL 없이) — 기존 APP_PY_SRC 와 동일 스펙 확인
    mod, rec = load_app({"PORT": "7860", "WORK_DIR": work}, work)
    check("from_pretrained(모델 ID)", rec.get("from_pretrained", ("", {}))[0] == "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
          str(rec.get("from_pretrained")))
    check("device_map/dtype 유지", rec["from_pretrained"][1] == {"device_map": "cuda:0", "dtype": "bfloat16"},
          str(rec["from_pretrained"][1]))
    check("WORK_DIR 생성", os.path.isdir(work))
    check("REF_AUDIO 기본 경로 = WORK_DIR/ref_audio.mp3", mod.REF_AUDIO == os.path.join(work, "ref_audio.mp3"),
          mod.REF_AUDIO)
    check("launch 0.0.0.0:7860", rec["demo"].launch_kw == dict(server_name="0.0.0.0", server_port=7860,
                                                             show_api=True, show_error=True),
          str(rec["demo"].launch_kw))
    api_names = sorted(c[3] for c in CLICKS)
    check("api_name 3종 유지", api_names == ["clone_voice", "clone_voice_studio", "set_ref"], str(api_names))
    check("clone_voice / set_ref / clone_voice_studio 존재",
          all(hasattr(mod, n) for n in ("clone_voice", "set_ref", "clone_voice_studio")))

    # 참조 음성 없이 생성하면 gradio.Error
    try:
        mod.clone_voice("안녕하세요")
        check("참조 음성 없을 때 오류", False)
    except Exception as exc:  # gradio.Error 스텁
        check("참조 음성 없을 때 오류", type(exc).__name__ == "Error", repr(exc))

    # 2) set_ref → clone_voice → 파일 생성 경로
    src = os.path.join(work, "up.mp3")
    open(src, "wb").write(b"ID3up")
    check("set_ref 반환", mod.set_ref(src, "참조 대사") == "ok:" + os.path.join(work, "ref_audio.mp3"),
          mod.set_ref(src, "참조 대사"))
    out = mod.clone_voice("안녕하세요. 테스트입니다.")
    check("출력 파일이 WORK_DIR 안", os.path.dirname(out) == work and out.endswith(".wav"), out)
    call = rec["model"].calls[-1]
    check("참조 대사 있으면 ref_text 모드", call.get("ref_text") == "참조 대사" and "x_vector_only_mode" not in call,
          str(call))
    check("language=Korean", call.get("language") == "Korean", str(call))
    out2 = mod.clone_voice_studio(os.path.join(work, "ref_audio.mp3"), "", "두 번째")
    check("ref_text 비면 x_vector_only_mode", rec["model"].calls[-1].get("x_vector_only_mode") is True,
          str(rec["model"].calls[-1]))
    check("스튜디오 출력", bool(out2))

    # 3) REF_AUDIO_URL 자동 다운로드(file:// 로 오프라인 검증)
    work2 = tempfile.mkdtemp(prefix="qwen_app_test2_")
    mod2, _ = load_app({"PORT": "7861", "WORK_DIR": work2, "REF_AUDIO_URL": "file://" + ref_url_src}, work2)
    check("REF_AUDIO_URL 다운로드", os.path.isfile(os.path.join(work2, "ref_audio.mp3")), work2)

    # 4) 존재하지 않는 WORK_DIR 도 만들어지는지(볼륨 미마운트 상황)
    work3 = os.path.join(tempfile.mkdtemp(prefix="qwen_app_test3_"), "nested", "workspace")
    load_app({"WORK_DIR": work3}, work3)
    check("중첩 WORK_DIR 자동 생성", os.path.isdir(work3), work3)

    print()
    if FAILS:
        print("실패 %d건: %s" % (len(FAILS), ", ".join(FAILS)))
        return 1
    print("모든 스모크 테스트 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
