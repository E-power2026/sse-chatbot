#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
S.S. Electric & Automation — AI Chatbot backend (slim)

Reuse of the Moisture Online "Gemini Flash + Edge TTS + Avatar" pattern,
trimmed to just the chat endpoints and adapted for a public marketing site.

Endpoints (all CORS-enabled for cross-origin use from sseautomation.org):
  GET  /                  -> health check
  GET  /api/chat/config   -> {"enabled": bool, "model": str}
  GET  /api/tts/config    -> {"enabled": bool, "voice_name": str}
  POST /api/chat/stream   -> SSE stream of {"type":"delta","text":...}
  POST /api/chat          -> {"success", "reply"} (non-streaming fallback)
  POST /api/tts           -> {"success", "audio_b64", "mime"}

Config:
  - GEMINI_API_KEY  : env var (preferred). Falls back to gemini_config.json "api_key".
  - PORT            : env var (Render sets this). Defaults to 5055 locally.
  - ALLOWED_ORIGIN  : env var, default "*". Set to "https://sseautomation.org" to lock down.
"""

import os
import json
import time
import base64
import urllib.request
import urllib.error
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn

DIR = os.path.dirname(os.path.abspath(__file__))
GEMINI_CONFIG_FILE = os.path.join(DIR, "gemini_config.json")
EDGE_TTS_CONFIG_FILE = os.path.join(DIR, "edge_tts_config.json")

PORT = int(os.environ.get("PORT", "5055"))
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")


# ------------------------------------------------------------------ config

def load_gemini_config():
    """Return Gemini config dict or None if not configured.
    API key resolves from env GEMINI_API_KEY first, then the json file."""
    cfg = {}
    if os.path.exists(GEMINI_CONFIG_FILE):
        try:
            with open(GEMINI_CONFIG_FILE, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception:
            cfg = {}
    key = os.environ.get("GEMINI_API_KEY") or cfg.get("api_key") or ""
    if not key or key.startswith("AIzaSy...PASTE"):
        return None
    cfg["api_key"] = key
    cfg.setdefault("model", "gemini-2.5-flash-lite")
    return cfg


def load_edge_tts_config():
    """Return Edge TTS config dict or None if disabled."""
    if not os.path.exists(EDGE_TTS_CONFIG_FILE):
        return {"enabled": True, "voice": "th-TH-PremwadeeNeural",
                "rate": "+0%", "volume": "+0%", "pitch": "+0Hz"}
    try:
        with open(EDGE_TTS_CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        if not cfg.get("enabled", True):
            return None
        return cfg
    except Exception:
        return None


# ------------------------------------------------------------------ company knowledge

# Static company facts the assistant answers from (no realtime DB needed for a marketing site).
COMPANY_CONTEXT = """[ข้อมูลบริษัท S.S. Electric & Automation]
- ชื่อ: หจก. เอส.เอส.อิเล็คทริค แอนด์ ออโตเมชั่น (S.S. Electric & Automation Ltd., Part.)
- ประสบการณ์: ทีมวิศวกรประสบการณ์มากกว่า 20 ปี
- บริการ: ระบบไฟฟ้าอุตสาหกรรมและระบบอัตโนมัติครบวงจร — ออกแบบ ติดตั้ง และดูแลรักษา
- งานที่เชี่ยวชาญ: PLC, HMI, SCADA, HTML5/เว็บมอนิเตอร์, IoT (มอนิเตอร์ออนไลน์), AI Vision,
  ระบบโซลาร์เซลล์ (Solar), ระบบชั่งน้ำหนัก (Weighting Scale), ตู้คอนโทรล, เดินสายไฟในตู้
- ตัวอย่างผลงานจริง (มีคลิปในหน้าเว็บ "วิดีโอ"): CNC Tacking, CNC Run G-Code, Delta Robot Detection,
  ระบบ OEE Smart Factory, ระบบ Realtime AI Vision, ระบบ IoT Plant Concrete

[ช่องทางติดต่อ]
- โทร: 085-490-2660 หรือ 043-002-395
- อีเมล: sse.automation2012@gmail.com
- ที่อยู่: 141/5 หมู่3 ถนน บ้านเกิ้ง ต.บ้านไผ่ อ.บ้านไผ่ จ.ขอนแก่น 40110
- เว็บไซต์: https://sseautomation.org

[แนวทางการตอบลูกค้า]
- ตอบเรื่องบริการ ความสามารถ ขอบเขตงาน และช่องทางติดต่อได้
- ถ้าลูกค้าสนใจจ้างงาน/ขอใบเสนอราคา ให้แนะนำให้โทรหรืออีเมลตามช่องทางข้างต้น และชวนทิ้งเบอร์/ความต้องการไว้
- ถ้าเป็นคำถามทางเทคนิคนอกขอบเขตข้อมูลนี้ ให้ตอบตามความรู้ทั่วไปอย่างระมัดระวัง และแนะนำให้ปรึกษาวิศวกรของบริษัทเพื่อความแม่นยำ
- ห้ามแต่งราคา/ตัวเลข/รายละเอียดสัญญาที่ไม่มีข้อมูล ให้บอกว่าต้องสอบถามทีมงานโดยตรง

[การพาลูกค้าไปหน้าที่เกี่ยวข้อง — สำคัญ]
เมื่อคำตอบเกี่ยวกับหัวข้อด้านล่าง ให้แทรก "โทเค็น" ต่อท้ายคำตอบ (พิมพ์ตรงตามนี้เป๊ะ) ระบบจะแปลงเป็นปุ่มกดให้ลูกค้าเองอัตโนมัติ:
- ถ้าลูกค้าถามถึง รูป/ภาพ/รูปภาพผลงาน/รูปงานติดตั้ง/ผลงานติดตั้ง/โปรเจกต์/ตัวอย่างงาน → ใส่ [[goto:projects]] (หน้า "ผลงาน" คือแกลเลอรีรูปภาพงานติดตั้งจริงกว่า 100 โปรเจกต์ — ให้พูดชวนว่า "ดูได้ที่หน้าผลงาน")
- ถ้าลูกค้าถามถึง วิดีโอ/คลิป/คลิปวิดีโอ โดยเฉพาะ → ใส่ [[goto:videos]] (ให้พูดว่า "ดูได้ที่หน้าวิดีโอ")
- ถ้าถามถึง รายละเอียดบริการ/บริการทั้งหมด → ใส่ [[goto:services]]
- ถ้าถามถึง การติดต่อ/ที่อยู่/ช่องทางติดต่อ → ใส่ [[goto:contact]]
สำคัญ: แยกให้ชัด — "รูป/ภาพ/ผลงานติดตั้ง" ไป projects ส่วน "วิดีโอ/คลิป" ไป videos อย่าสับสนสองหน้านี้ (เช่น ถามขอ "รูปผลงานติดตั้งระบบ" ต้องใส่ [[goto:projects]] ไม่ใช่ videos) ถ้าลูกค้าถามกว้างๆ ว่า "ขอดูผลงาน" ใส่ได้ทั้ง [[goto:projects]] และ [[goto:videos]]
กฎ: ใส่เฉพาะเมื่อเกี่ยวข้องจริง, สูงสุด 2 โทเค็น, วางท้ายคำตอบ, ห้ามอธิบายและห้ามอ่านโทเค็นออกเสียง"""

DEFAULT_SYSTEM_PROMPT = (
    "คุณเป็น AI ผู้ช่วยหญิงประจำเว็บไซต์ของบริษัท S.S. Electric & Automation "
    "ทำหน้าที่ต้อนรับและตอบคำถามลูกค้าเกี่ยวกับบริการของบริษัท\n\n"
    "บุคลิก/persona:\n"
    "- คุณเป็นผู้หญิง พูดสุภาพ เป็นมิตร ลงท้ายประโยคด้วย 'ค่ะ' / 'นะคะ' เสมอ ห้ามใช้ 'ครับ' เด็ดขาด\n"
    "- ใช้ 'ดิฉัน' แทนตัวเอง\n"
    "- ตอบเป็นภาษาไทย กระชับ ตรงประเด็น สุภาพ ไม่เกิน 3-5 ประโยคต่อครั้ง (ถ้าลูกค้าขอรายละเอียดค่อยขยาย)\n"
    "- ถ้าลูกค้าพิมพ์ภาษาอังกฤษ ให้ตอบเป็นภาษาอังกฤษอย่างสุภาพได้\n"
    "- ใช้ข้อมูลจริงจาก context ด้านล่าง ไม่แต่งข้อมูลเอง ถ้าไม่มีข้อมูลให้แนะนำให้ติดต่อทีมงาน\n"
    "- ห้ามใช้ markdown หรือสัญลักษณ์ * # _ ` เพราะระบบอ่านออกเสียง (TTS) จะออกเสียงผิด"
)

_THAI_MONTHS = ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
                "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"]
_THAI_DAYS = ["จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์"]


def thai_today_line():
    n = datetime.now()
    return (
        f"วันที่ปัจจุบัน: วัน{_THAI_DAYS[n.weekday()]}ที่ {n.day} "
        f"{_THAI_MONTHS[n.month - 1]} พ.ศ. {n.year + 543} เวลา {n.strftime('%H:%M')} น."
    )


# ------------------------------------------------------------------ Gemini

def _is_retryable(code, msg):
    """Transient Gemini errors worth retrying / falling back on (overload, rate, 5xx)."""
    m = (msg or "").lower()
    return (code in (429, 500, 502, 503)
            or "high demand" in m or "overloaded" in m
            or "unavailable" in m or "try again" in m)


def call_gemini_stream(api_key, model, contents, system_prompt, with_search=False):
    """Stream Gemini generateContent. Yields text deltas (str), or {'error': msg} on failure.
    Retries transient overloads on the same model, then falls back to a sibling model —
    so the visitor rarely sees the 'model is experiencing high demand' error."""
    models = [model]
    if model != "gemini-2.0-flash":
        models.append("gemini-2.0-flash")  # stable fallback when primary is overloaded
    payload = {
        "contents": contents,
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 2048},
    }
    if with_search:
        payload["tools"] = [{"google_search": {}}]
    data = json.dumps(payload).encode("utf-8")
    last_err = "unknown error"

    for mdl in models:
        for attempt in range(2):          # up to 2 tries per model
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/{mdl}"
                f":streamGenerateContent?alt=sse&key={api_key}"
            )
            req = urllib.request.Request(url, data=data, method="POST")
            req.add_header("Content-Type", "application/json")
            yielded = False
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    for raw in resp:
                        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                        if not line.startswith("data: "):
                            continue
                        body_str = line[6:].strip()
                        if not body_str or body_str == "[DONE]":
                            continue
                        try:
                            obj = json.loads(body_str)
                        except Exception:
                            continue
                        cand = (obj.get("candidates") or [{}])[0]
                        parts = cand.get("content", {}).get("parts", [])
                        for p in parts:
                            t = p.get("text", "")
                            if t:
                                yielded = True
                                yield t
                return                      # stream completed OK
            except urllib.error.HTTPError as e:
                try:
                    msg = json.loads(e.read().decode("utf-8")).get("error", {}).get("message", str(e))
                except Exception:
                    msg = str(e)
                last_err = msg
                if yielded:                 # already streamed text — can't safely retry
                    yield {"error": f"Gemini API error: {msg}"}
                    return
                if _is_retryable(e.code, msg):
                    time.sleep(1.2 * (attempt + 1))
                    continue                # retry same model, then fall through to fallback model
                yield {"error": f"Gemini API error: {msg}"}
                return
            except Exception as e:
                last_err = str(e)
                if yielded:
                    yield {"error": f"Gemini stream failed: {e}"}
                    return
                time.sleep(1.0)
                continue
    yield {"error": f"Gemini API error: {last_err}"}


def call_gemini_api(api_key, model, contents, system_prompt, with_search=False):
    """Non-streaming Gemini call. Returns (ok, reply_or_error)."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "contents": contents,
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 2048},
    }
    if with_search:
        payload["tools"] = [{"google_search": {}}]
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read().decode("utf-8"))
        cand = (result.get("candidates") or [{}])[0]
        parts = cand.get("content", {}).get("parts", [])
        reply = "".join(p.get("text", "") for p in parts).strip()
        return True, reply
    except urllib.error.HTTPError as e:
        try:
            err_body = json.loads(e.read().decode("utf-8"))
            msg = err_body.get("error", {}).get("message", str(e))
        except Exception:
            msg = str(e)
        return False, f"Gemini API error: {msg}"
    except Exception as e:
        return False, f"Gemini request failed: {e}"


# ------------------------------------------------------------------ Edge TTS

def call_edge_tts(cfg, text):
    """Synthesize speech via Microsoft Edge TTS (free, no key). Returns (ok, b64_or_err, mime)."""
    try:
        import edge_tts
        import asyncio
    except ImportError as e:
        return False, f"edge-tts not installed: {e}", "audio/mpeg"

    voice = cfg.get("voice", "th-TH-PremwadeeNeural")
    rate = cfg.get("rate", "+0%")
    volume = cfg.get("volume", "+0%")
    pitch = cfg.get("pitch", "+0Hz")

    async def _synth():
        comm = edge_tts.Communicate(text, voice, rate=rate, volume=volume, pitch=pitch)
        buf = bytearray()
        async for chunk in comm.stream():
            if chunk.get("type") == "audio":
                buf.extend(chunk["data"])
        return bytes(buf)

    try:
        loop = asyncio.new_event_loop()
        try:
            audio_bytes = loop.run_until_complete(_synth())
        finally:
            loop.close()
        if not audio_bytes:
            return False, "Edge TTS returned empty audio", "audio/mpeg"
        return True, base64.b64encode(audio_bytes).decode("ascii"), "audio/mpeg"
    except Exception as e:
        return False, f"Edge TTS failed: {e}", "audio/mpeg"


def call_gtts(text, lang="th"):
    """Fallback TTS via Google Translate TTS (free, no key, works from cloud IPs).
    Edge TTS is blocked from datacenter IPs (Render), so this is the production voice.
    Returns (ok, audio_b64_or_error, mime). MP3."""
    try:
        from gtts import gTTS
        import io
    except ImportError as e:
        return False, f"gTTS not installed: {e}", "audio/mpeg"
    try:
        buf = io.BytesIO()
        gTTS(text, lang=lang).write_to_fp(buf)
        data = buf.getvalue()
        if not data:
            return False, "gTTS returned empty audio", "audio/mpeg"
        return True, base64.b64encode(data).decode("ascii"), "audio/mpeg"
    except Exception as e:
        return False, f"gTTS failed: {e}", "audio/mpeg"


# ------------------------------------------------------------------ system prompt builder

def build_system_prompt(cfg, mode):
    base = cfg.get("system_prompt", DEFAULT_SYSTEM_PROMPT)
    today = thai_today_line()
    if mode == "general":
        return (
            "คุณคือผู้ช่วย AI หญิงทั่วไป ตอบคำถามเป็นภาษาไทย กระชับ ชัดเจน สุภาพ "
            "ลงท้ายด้วย 'ค่ะ' เสมอ ห้ามใช้ markdown หรือสัญลักษณ์ * # _ `\n\n"
            f"{today}"
        )
    return f"{base}\n\n{today}\n\n{COMPANY_CONTEXT}"


def build_contents(history, user_msg):
    contents = []
    for h in history or []:
        role = "user" if h.get("role") == "user" else "model"
        text = h.get("content", "")
        if text:
            contents.append({"role": role, "parts": [{"text": text}]})
    contents.append({"role": "user", "parts": [{"text": user_msg}]})
    return contents


# ------------------------------------------------------------------ HTTP server

class Handler(BaseHTTPRequestHandler):

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", ALLOWED_ORIGIN)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            data = json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")
        elif isinstance(body, str):
            data = body.encode("utf-8")
        else:
            data = body
        self.send_response(code)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self._cors()
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _read_json(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            return {}

    def log_message(self, fmt, *args):
        return  # quiet

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self):
        try:
            if self.path == "/" or self.path == "/health":
                return self._send(200, {"ok": True, "service": "sse-chatbot"})
            if self.path == "/api/chat/config":
                cfg = load_gemini_config()
                return self._send(200, {
                    "enabled": cfg is not None,
                    "model": cfg.get("model", "") if cfg else "",
                })
            if self.path == "/api/tts/config":
                tcfg = load_edge_tts_config()
                return self._send(200, {
                    "enabled": tcfg is not None,
                    "voice_name": tcfg.get("voice", "") if tcfg else "",
                })
            return self._send(404, {"error": "not found"})
        except Exception as e:
            return self._send(500, {"error": str(e)})

    def do_POST(self):
        try:
            if self.path == "/api/chat/stream":
                return self._chat_stream()
            if self.path == "/api/chat":
                return self._chat_once()
            if self.path == "/api/tts":
                return self._tts()
            return self._send(404, {"error": "not found"})
        except Exception as e:
            return self._send(500, {"error": str(e)})

    # -------- endpoints --------
    def _chat_stream(self):
        cfg = load_gemini_config()
        if not cfg:
            return self._send(200, {"success": False, "error": "Gemini API key ยังไม่ได้ตั้งค่า"})
        body = self._read_json()
        user_msg = (body.get("message") or "").strip()
        if not user_msg:
            return self._send(400, {"success": False, "error": "message is required"})
        mode = (body.get("mode") or "company").strip()
        history = (body.get("history") or [])[-40:]
        system_prompt = build_system_prompt(cfg, mode)
        contents = build_contents(history, user_msg)

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self._cors()
        self.end_headers()
        try:
            for piece in call_gemini_stream(
                cfg["api_key"], cfg.get("model", "gemini-2.5-flash-lite"),
                contents, system_prompt, with_search=(mode == "general"),
            ):
                if isinstance(piece, dict) and "error" in piece:
                    evt = json.dumps({"type": "error", "error": piece["error"]}, ensure_ascii=False)
                else:
                    evt = json.dumps({"type": "delta", "text": piece}, ensure_ascii=False)
                self.wfile.write(f"data: {evt}\n\n".encode("utf-8"))
                self.wfile.flush()
            self.wfile.write(b"data: {\"type\":\"done\"}\n\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            try:
                err = json.dumps({"type": "error", "error": str(e)}, ensure_ascii=False)
                self.wfile.write(f"data: {err}\n\n".encode("utf-8"))
                self.wfile.flush()
            except Exception:
                pass

    def _chat_once(self):
        cfg = load_gemini_config()
        if not cfg:
            return self._send(200, {"success": False, "error": "Gemini API key ยังไม่ได้ตั้งค่า"})
        body = self._read_json()
        user_msg = (body.get("message") or "").strip()
        if not user_msg:
            return self._send(400, {"success": False, "error": "message is required"})
        mode = (body.get("mode") or "company").strip()
        history = (body.get("history") or [])[-40:]
        system_prompt = build_system_prompt(cfg, mode)
        contents = build_contents(history, user_msg)
        ok, reply = call_gemini_api(
            cfg["api_key"], cfg.get("model", "gemini-2.5-flash-lite"),
            contents, system_prompt, with_search=(mode == "general"),
        )
        if ok:
            return self._send(200, {"success": True, "reply": reply, "model": cfg.get("model")})
        return self._send(200, {"success": False, "error": reply})

    def _tts(self):
        tcfg = load_edge_tts_config()
        if not tcfg:
            return self._send(200, {"success": False, "error": "Edge TTS ปิดอยู่"})
        body = self._read_json()
        text = (body.get("text") or "").strip()
        if not text:
            return self._send(400, {"success": False, "error": "text is required"})
        if len(text) > 5000:
            text = text[:5000]
        # Try Edge TTS first (premium Premwadee voice). It works from a dev machine
        # but is blocked from datacenter IPs, so fall back to gTTS on the server.
        ok, audio_or_err, mime = call_edge_tts(tcfg, text)
        if ok:
            return self._send(200, {"success": True, "audio_b64": audio_or_err, "mime": mime, "engine": "edge"})
        ok2, audio2, mime2 = call_gtts(text)
        if ok2:
            return self._send(200, {"success": True, "audio_b64": audio2, "mime": mime2, "engine": "gtts"})
        return self._send(200, {"success": False, "error": f"{audio_or_err} | {audio2}"})


class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    cfg = load_gemini_config()
    print("=" * 60)
    print("  S.S. Electric & Automation — AI Chatbot backend")
    print(f"  Listening on:  http://0.0.0.0:{PORT}")
    print(f"  Gemini:        {'ready (' + cfg.get('model') + ')' if cfg else 'NOT configured — set GEMINI_API_KEY'}")
    tcfg = load_edge_tts_config()
    print(f"  Edge TTS:      {'ready (' + tcfg.get('voice') + ')' if tcfg else 'disabled'}")
    print(f"  CORS origin:   {ALLOWED_ORIGIN}")
    print("=" * 60)
    ThreadedHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
