"""회의 녹음 전사(받아 적기) 성능 점검.

시험 원고(회의 대화)를 무료 음성 합성(edge-tts, 없으면 Windows 음성)으로 읽혀 회의실처럼 울림·소음을 섞고
폰 녹음과 같은 AAC(m4a)로 만든 뒤, 여러 설정으로 받아 적어 글자 오류율(CER)·핵심 용어 인식률·속도를 잰다.
원고는 지어낸 시험 대화라 실제 업무 내용·녹음은 쓰지 않는다.

  python scripts/stt_bench.py            # 전체 (모델을 처음 쓰면 내려받음)
  python scripts/stt_bench.py --quick    # 현재 설정 + 개선 설정만
결과: reports/meetings/bench/<시각>/result.json, 변형별 전사 *.txt
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
BENCH_DIR = REPO_ROOT / "reports" / "meetings" / "bench"
RATE = 16000

VOICES = {"A": "ko-KR-InJoonNeural", "B": "ko-KR-SunHiNeural", "C": "ko-KR-HyunsuNeural"}
GAIN_DB = {"A": 0.0, "B": -3.0, "C": -9.0}

SCRIPT = [
    ("A", "오늘은 EOL 튜닝 간이 프로그램 설계 검토 회의를 하겠습니다."),
    ("B", "네, 먼저 SW 설계서 초안부터 보시죠. 검사 항목은 9번, 10번, 12번 세 가지로 확정했습니다."),
    ("A", "체크섬은 정상품 값으로 비교하기로 했고요, EEPROM Read-back 시험은 기능 테스트 때 꼭 넣어 주세요."),
    ("C", "작업파일은 마스터와 슬레이브로 나눠서 관리하겠습니다. 생산 카운트 시작 번호는 10000번으로 하겠습니다."),
    ("B", "리포트 CSV 열은 시리얼 번호, 검사 시각, 판정, 튜닝 값 순서로 정리하겠습니다."),
    ("A", "택타임 목표는 한 대당 45초 이내입니다. 합격률은 98퍼센트 이상 나와야 합니다."),
    ("C", "시뮬레이터로 공정 흐름 시험을 먼저 하고, 12월 21일에 실장비로 확인하겠습니다."),
    ("A", "배포는 12월 22일 오전에 공정 PC에 설치하는 걸로 하죠. 사용자 매뉴얼도 같이 전달하겠습니다."),
    ("-", ""),
    ("B", "그린코어 마스터지그 건은 지라에서 완료 처리했습니다."),
    ("A", "좋습니다. 액션 아이템 정리하겠습니다. 이 대리는 설계서를 내일까지 올려 주시고, 박 과장님은 작업파일 정리를 21일까지 부탁드립니다."),
    ("C", "네, 알겠습니다. 다음 회의는 12월 23일 오후 2시에 하겠습니다."),
]

TERMS = {
    "EOL": ["eol", "이오엘"], "튜닝": ["튜닝"], "설계서": ["설계서"], "체크섬": ["체크섬"], "정상품": ["정상품"],
    "EEPROM": ["eeprom", "이이피롬", "이피롬"], "Read-back": ["readback", "리드백"], "마스터": ["마스터"], "슬레이브": ["슬레이브"],
    "10000번": ["10000번", "만번", "1만번"], "CSV": ["csv", "씨에스브이"], "시리얼": ["시리얼"], "택타임": ["택타임"],
    "45초": ["45초", "사십오초"], "98퍼센트": ["98퍼센트", "98%", "구십팔퍼센트"], "시뮬레이터": ["시뮬레이터"],
    "12월 21일": ["12월21일"], "12월 22일": ["12월22일"], "그린코어": ["그린코어"], "마스터지그": ["마스터지그"],
    "지라": ["지라", "jira"], "액션 아이템": ["액션아이템"], "12월 23일": ["12월23일"], "오후 2시": ["오후2시", "오후두시"],
}

GLOSSARY = "EOL, 튜닝, SW 설계서, 체크섬, 정상품, EEPROM, Read-back, 작업파일, 마스터, 슬레이브, CSV, 시리얼, 택타임, 합격률, 시뮬레이터, 공정 PC, 그린코어, 마스터지그, 지라, 액션 아이템"

HALLUCINATIONS = ("시청해 주셔서 감사합니다", "시청해주셔서 감사합니다", "구독과 좋아요", "구독 좋아요", "MBC 뉴스", "다음 영상에서")


def say(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def reference_text() -> str:
    return " ".join(t for s, t in SCRIPT if s != "-")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text).lower()
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    return re.sub(r"[\s\W_]+", "", text)


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        prev = cur
    return prev[-1]


def cer(ref: str, hyp: str) -> float:
    r, h = normalize(ref), normalize(hyp)
    return edit_distance(r, h) / max(1, len(r))


def term_recall(hyp: str) -> tuple[float, list[str]]:
    h = normalize(hyp)
    missed = [k for k, alts in TERMS.items() if not any(normalize(a) in h for a in alts)]
    return 1 - len(missed) / len(TERMS), missed


def hallucinated(hyp: str) -> list[str]:
    return [p for p in HALLUCINATIONS if normalize(p) in normalize(hyp)]


def _pip(pkg: str) -> bool:
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", pkg], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode == 0


def tts(text: str, voice: str, out: Path) -> Path:
    try:
        import edge_tts  # type: ignore
    except ImportError:
        if not _pip("edge-tts"):
            raise
        import edge_tts  # type: ignore
    import asyncio

    asyncio.run(edge_tts.Communicate(text, voice).save(str(out)))
    return out


def decode(path: Path):
    import av  # type: ignore
    import numpy as np  # type: ignore

    chunks = []
    with av.open(str(path)) as container:
        rs = av.AudioResampler(format="s16", layout="mono", rate=RATE)
        for frame in container.decode(audio=0):
            chunks.extend(f.to_ndarray().reshape(-1) for f in rs.resample(frame))
        chunks.extend(f.to_ndarray().reshape(-1) for f in rs.resample(None))
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def build_audio(work: Path) -> dict[str, Path]:
    import numpy as np  # type: ignore

    rng = np.random.default_rng(7)
    parts = []
    for i, (spk, text) in enumerate(SCRIPT):
        if spk == "-":
            parts.append(np.zeros(RATE * 15, dtype=np.float32))
            continue
        mp3 = tts(text, VOICES[spk], work / f"utt{i:02d}.mp3")
        parts.append(decode(mp3) * (10 ** (GAIN_DB[spk] / 20)))
        parts.append(np.zeros(int(RATE * rng.uniform(0.4, 0.9)), dtype=np.float32))
    clean = np.concatenate(parts)
    ir_len = int(RATE * 0.35)
    ir = rng.standard_normal(ir_len).astype(np.float32) * np.exp(-np.arange(ir_len) / (RATE * 0.07)).astype(np.float32)
    ir[0] = 1.0
    ir /= np.sqrt(np.sum(ir ** 2))
    n = len(clean) + ir_len - 1
    size = 1 << (n - 1).bit_length()
    wet = np.fft.irfft(np.fft.rfft(clean, size) * np.fft.rfft(ir, size), size)[: len(clean)].astype(np.float32)
    white = rng.standard_normal(len(clean)).astype(np.float32)
    spec = np.fft.rfft(white)
    spec /= np.maximum(1.0, np.sqrt(np.arange(len(spec))))
    pink = np.fft.irfft(spec, len(clean)).astype(np.float32)
    hum = 0.3 * np.sin(2 * np.pi * 120 * np.arange(len(clean)) / RATE).astype(np.float32)
    noise = pink / (np.std(pink) + 1e-9) + hum
    speech_rms = np.sqrt(np.mean(wet[np.abs(wet) > 0.01] ** 2))
    noise *= speech_rms / (10 ** (14 / 20)) / (np.sqrt(np.mean(noise ** 2)) + 1e-9)
    room = wet + noise
    room *= 0.7 / max(1e-6, float(np.max(np.abs(room))))
    clean *= 0.7 / max(1e-6, float(np.max(np.abs(clean))))
    return {"clean": write_m4a(clean, work / "clean.m4a"), "room": write_m4a(room, work / "room.m4a")}


def write_m4a(samples, path: Path) -> Path:
    import av  # type: ignore
    import numpy as np  # type: ignore

    try:
        with av.open(str(path), "w", format="mp4") as out:
            st = out.add_stream("aac", rate=RATE)
            st.bit_rate = 64000
            try:
                st.layout = "mono"
            except Exception:
                st.codec_context.layout = "mono"
            step = RATE
            for i in range(0, len(samples), step):
                frame = av.AudioFrame.from_ndarray(samples[i:i + step].astype(np.float32).reshape(1, -1), format="fltp", layout="mono")
                frame.sample_rate = RATE
                for pkt in st.encode(frame):
                    out.mux(pkt)
            for pkt in st.encode(None):
                out.mux(pkt)
        return path
    except Exception as exc:
        say(f"m4a 만들기 실패({exc}), wav 로 대신")
        import wave

        wav = path.with_suffix(".wav")
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
        return wav


def model_path(model: str) -> str:
    """Windows 는 허깅페이스 캐시의 심볼릭 링크를 못 만드는 경우가 있어, 모델을 보통 폴더로 받아 둔다."""
    if model == "small" or Path(model).is_dir():
        return model
    from faster_whisper import download_model  # type: ignore

    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "AutoReport" / "whisper" / model
    if not (base / "model.bin").is_file():
        say(f"  모델 받기: {model} → {base}")
        download_model(model, output_dir=str(base))
    return str(base)


def transcribe(audio_path: Path, model: str, threads: int, opts: dict[str, Any]) -> dict[str, Any]:
    from faster_whisper import WhisperModel  # type: ignore

    t0 = time.time()
    whisper = WhisperModel(model_path(model), device="cpu", compute_type="int8", cpu_threads=threads)
    load = time.time() - t0
    audio = decode(audio_path)
    t1 = time.time()
    segments, info = whisper.transcribe(audio, language="ko", **opts)
    segs = [s for s in segments]
    took = time.time() - t1
    text = " ".join(s.text.strip() for s in segs if s.text.strip())
    duration = len(audio) / RATE
    return {"text": text, "segments": len(segs), "load_s": round(load, 1), "took_s": round(took, 1), "duration_s": round(duration, 1),
            "rtf": round(took / max(1.0, duration), 3)}


PROMPT = "회의 녹음입니다. 자주 나오는 말: " + GLOSSARY + "."


def variants(mode: str, hotwords_ok: bool, threads_hi: int) -> list[tuple[str, str, Path | str, int, dict[str, Any]]]:
    base = {"vad_filter": True, "beam_size": 5}
    better = {"vad_filter": True, "beam_size": 5, "condition_on_previous_text": False,
              "vad_parameters": {"min_silence_duration_ms": 700, "speech_pad_ms": 300}, "no_speech_threshold": 0.6}
    hot = dict(better, hotwords=GLOSSARY) if hotwords_ok else dict(better, initial_prompt=PROMPT)
    prompt = dict(base, initial_prompt=PROMPT)
    if mode == "medium2":
        both = dict(hot, initial_prompt="회의 녹음입니다. 회의명: EOL 튜닝 간이 프로그램 설계 검토.")
        return [("medium+hotwords·6스레드", "medium", "room", 6, hot), ("medium+hotwords+회의명 프롬프트·6스레드", "medium", "room", 6, both),
                ("small+hotwords+회의명 프롬프트", "small", "room", 4, dict(both))]
    if mode == "medium":
        return [("medium+용어 프롬프트·6스레드", "medium", "room", 6, prompt), ("medium+용어 프롬프트·9스레드", "medium", "room", 9, prompt),
                ("medium+용어 프롬프트·깨끗한 녹음", "medium", "clean", 9, prompt), ("large-v3+용어 프롬프트", "large-v3", "room", 9, prompt)]
    if mode == "turbo":
        return [("turbo(현재 옵션)", "large-v3-turbo", "room", 4, base), ("turbo+용어 프롬프트", "large-v3-turbo", "room", 4, prompt),
                ("turbo+hotwords", "large-v3-turbo", "room", 4, hot), ("turbo+용어 프롬프트·6스레드", "large-v3-turbo", "room", 6, prompt),
                ("small+용어 프롬프트", "small", "room", 4, prompt), ("turbo+용어 프롬프트·깨끗한 녹음", "large-v3-turbo", "clean", 4, prompt)]
    out = [("현재(small)", "small", "room", 4, base), ("small+용어집", "small", "room", threads_hi, hot),
           ("turbo+용어집", "large-v3-turbo", "room", threads_hi, hot)]
    if mode == "full":
        out += [("현재(small)·깨끗한 녹음", "small", "clean", 4, base), ("medium+용어집", "medium", "room", threads_hi, hot),
                ("turbo(용어집 없음)", "large-v3-turbo", "room", threads_hi, better)]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--turbo", action="store_true", help="large-v3-turbo 옵션 비교")
    ap.add_argument("--medium", action="store_true", help="medium·large-v3 비교")
    ap.add_argument("--medium2", action="store_true", help="medium hotwords 비교")
    ap.add_argument("--audio", default="", help="이미 만든 시험 녹음 폴더(다시 합성하지 않음)")
    args = ap.parse_args(argv)
    import inspect

    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
        except Exception:
            pass
    import faster_whisper  # type: ignore
    from faster_whisper import WhisperModel  # type: ignore

    if not args.audio and (args.turbo or args.medium or args.medium2):
        made = sorted(p.parent for p in BENCH_DIR.glob("*/room.m4a"))
        args.audio = str(made[-1]) if made else ""
    work = Path(args.audio) if args.audio else BENCH_DIR / datetime.now().strftime("%Y%m%d_%H%M")
    work.mkdir(parents=True, exist_ok=True)
    cores = os.cpu_count() or 4
    threads_hi = max(4, min(16, cores // 2 if cores >= 8 else cores))
    env = {"python": sys.version.split()[0], "faster_whisper": getattr(faster_whisper, "__version__", "?"), "cpu": platform.processor(),
           "cores": cores, "threads": threads_hi, "machine": platform.machine()}
    hotwords_ok = "hotwords" in inspect.signature(WhisperModel.transcribe).parameters
    env["hotwords"] = hotwords_ok
    say(f"환경: {env}")
    audio = {"clean": work / "clean.m4a", "room": work / "room.m4a"}
    if not all(p.exists() for p in audio.values()):
        say("시험 녹음 만들기 (음성 합성 · 회의실 울림 · 소음 · AAC)")
        audio = build_audio(work)
    ref = reference_text()
    (work / "reference.txt").write_text(ref, encoding="utf-8")
    results = []
    mode = "turbo" if args.turbo else "medium" if args.medium else "medium2" if args.medium2 else "quick" if args.quick else "full"
    result_name = f"result_{mode}.json" if mode in ("turbo", "medium", "medium2") else "result.json"
    for name, model, cond, threads, opts in variants(mode, hotwords_ok, threads_hi):
        say(f"전사: {name} ({model}, 스레드 {threads})")
        try:
            r = transcribe(Path(audio[cond]), model, threads, opts)
        except Exception as exc:
            say(f"  실패: {type(exc).__name__}: {exc}")
            results.append({"name": name, "model": model, "error": f"{type(exc).__name__}: {exc}"[:300]})
            continue
        recall, missed = term_recall(r["text"])
        r.update(name=name, model=model, audio=cond, threads=threads, cer=round(cer(ref, r["text"]), 4), term_recall=round(recall, 3),
                 missed=missed, hallucination=hallucinated(r["text"]))
        (work / f"{re.sub(r'[^0-9A-Za-z가-힣]+', '_', name)}.txt").write_text(r["text"], encoding="utf-8")
        say(f"  CER {r['cer']:.1%} · 용어 {r['term_recall']:.0%} · {r['took_s']}초/{r['duration_s']}초(RTF {r['rtf']}) · 놓친 용어 {missed}")
        results.append(r)
        (work / result_name).write_text(json.dumps({"env": env, "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / result_name).write_text(json.dumps({"env": env, "results": results, "done": True}, ensure_ascii=False, indent=1), encoding="utf-8")
    say(f"완료: {work / result_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
