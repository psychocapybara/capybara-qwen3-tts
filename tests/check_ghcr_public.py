#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GHCR 익명(무로그인) pull 가능 여부 실제 확인.

GitHub Actions 빌드가 끝난 뒤, RunPod 처럼 자격증명 없는 클라이언트가
  · 토큰 발급(https://ghcr.io/token)
  · 매니페스트 조회  → 200 (public) / 401·403 (private)
  · 첫 레이어 blob HEAD → 실제 다운로드 가능 여부
를 확인한다. 사용법:  python3 tests/check_ghcr_public.py [owner/repo:tag]
"""
import json
import sys
import urllib.error
import urllib.request

REF = sys.argv[1] if len(sys.argv) > 1 else "psychocapybara/capybara-qwen3-tts:latest"
REPO, TAG = REF.split(":", 1) if ":" in REF else (REF, "latest")


def get(url, headers=None, method="GET"):
    req = urllib.request.Request(url, headers=headers or {}, method=method)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.status, dict(resp.headers), resp.read()


def main():
    print("대상:", f"ghcr.io/{REPO}:{TAG}")
    token_url = f"https://ghcr.io/token?service=ghcr.io&scope=repository:{REPO}:pull"
    try:
        status, _, body = get(token_url)
    except urllib.error.HTTPError as exc:
        print(f"FAIL 토큰 발급 HTTP {exc.code}: {exc.read()[:300]!r}")
        return 1
    token = json.loads(body).get("token") or ""
    print(f"OK   익명 토큰 발급 HTTP {status} (token {len(token)}자)")
    if not token:
        print("FAIL 토큰이 비어 있습니다")
        return 1

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": ("application/vnd.oci.image.index.v1+json, "
                   "application/vnd.docker.distribution.manifest.list.v2+json, "
                   "application/vnd.oci.image.manifest.v1+json, "
                   "application/vnd.docker.distribution.manifest.v2+json"),
    }
    url = f"https://ghcr.io/v2/{REPO}/manifests/{TAG}"
    try:
        status, resp_headers, body = get(url, headers)
    except urllib.error.HTTPError as exc:
        print(f"FAIL 매니페스트 HTTP {exc.code}: {exc.read()[:300]!r} → private 이거나 태그 없음")
        return 2
    print(f"OK   매니페스트 HTTP {status} · {resp_headers.get('Content-Type')} · {len(body)/1e6:.2f}MB")
    manifest = json.loads(body)
    if "manifests" in manifest:
        for m in manifest["manifests"]:
            print("     platform", m.get("platform"), m["digest"][:19], f"{m['size']/1e6:.1f}MB")
        digest = manifest["manifests"][0]["digest"]
        status, resp_headers, body = get(f"https://ghcr.io/v2/{REPO}/manifests/{digest}", headers)
        manifest = json.loads(body)
    else:
        print("     단일 이미지 매니페스트(docker pull 호환)")

    layers = manifest.get("layers") or []
    total = sum(l.get("size", 0) for l in layers)
    print(f"OK   레이어 {len(layers)}개 · 총 {total/1e9:.2f}GB(압축)")
    if layers:
        status, _, _ = get(f"https://ghcr.io/v2/{REPO}/blobs/{layers[-1]['digest']}", headers, method="HEAD")
        print(f"OK   마지막 레이어 HEAD HTTP {status} (익명 다운로드 가능)")
    cfg = manifest.get("config") or {}
    if cfg.get("size"):
        print(f"     config blob {cfg['size']/1024:.1f}KB")
    print("결론: 익명 pull 가능 (Public)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
