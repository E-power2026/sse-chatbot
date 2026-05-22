# SSE Chatbot Backend

AI chatbot backend สำหรับเว็บ S.S. Electric & Automation (sseautomation.org)
ใช้ Gemini Flash (streaming) + Microsoft Edge TTS (เสียงผู้หญิง Premwadee)
ดัดแปลงจาก pattern ของโปรเจกต์ Moisture Online (ดู Gemini-AI-Chatbot-Cookbook.md)

วิดเจ็ตหน้าเว็บ (chat-widget.js + Avatar) อยู่บน Netlify ส่วน backend นี้รันแยกบน Render
แล้ววิดเจ็ตเรียกข้าม domain มาที่ backend นี้ (เปิด CORS ไว้แล้ว)

## Endpoints
| Method | Path | ใช้ทำอะไร |
|---|---|---|
| GET  | `/health` | health check (Render ใช้เช็ก) |
| GET  | `/api/chat/config` | วิดเจ็ตเช็กว่าพร้อมไหม |
| GET  | `/api/tts/config`  | เช็กว่าเสียงเปิดอยู่ไหม |
| POST | `/api/chat/stream` | คุยกับ Gemini (SSE streaming) |
| POST | `/api/chat`        | คุยแบบไม่ stream (สำรอง) |
| POST | `/api/tts`         | แปลงข้อความเป็นเสียง (Edge TTS) |

## Environment variables
| ตัวแปร | จำเป็น | ค่า |
|---|---|---|
| `GEMINI_API_KEY` | ✅ ใช่ | Gemini API key (จาก Google AI Studio) — **ตั้งใน Render ไม่ต้องเขียนลงไฟล์** |
| `ALLOWED_ORIGIN` | แนะนำ | `https://sseautomation.org` (ล็อกให้เรียกได้เฉพาะเว็บเรา) — ค่าเริ่มต้น `*` |
| `PORT` | ไม่ | Render ตั้งให้อัตโนมัติ; รันในเครื่องค่าเริ่มต้น 5055 |

## รันในเครื่อง (ทดสอบ)
```bash
pip install -r requirements.txt
# Windows PowerShell:
$env:GEMINI_API_KEY="AIza...your_key"; python app.py
# bash:
GEMINI_API_KEY="AIza...your_key" python app.py
```
เปิด http://localhost:5055/health ต้องได้ `{"ok": true}`

## Deploy ขึ้น Render (ฟรี)

> Render web service ต้อง deploy ผ่าน Git repo (GitHub) — ทำครั้งเดียว ครั้งต่อไป push แล้ว auto-deploy

1. **สร้าง GitHub repo** แล้ว push โฟลเดอร์นี้ขึ้นไป (ดูคำสั่งด้านล่าง — repo นี้ git init ไว้ให้แล้ว)
2. ไป https://dashboard.render.com → **New +** → **Web Service**
3. เชื่อม GitHub repo ที่เพิ่ง push
4. Render จะอ่าน `render.yaml` ให้เอง (Blueprint) — หรือถ้าตั้งเอง:
   - **Runtime:** Python 3
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python app.py`
   - **Health Check Path:** `/health`
   - **Plan:** Free
5. ไปแท็บ **Environment** → เพิ่ม:
   - `GEMINI_API_KEY` = (key ของคุณ)
   - `ALLOWED_ORIGIN` = `https://sseautomation.org`
6. กด **Deploy** รอจนขึ้น "Live" → จะได้ URL เช่น `https://sse-chatbot.onrender.com`
7. ทดสอบ: เปิด `https://<your-url>/api/chat/config` ต้องได้ `{"enabled": true, ...}`
8. เอา URL นั้นไปใส่ใน `chat-widget.js` (ตัวแปร `API_BASE`) บนเว็บ Netlify แล้ว deploy เว็บใหม่

### push ขึ้น GitHub (ตัวอย่าง)
```bash
git remote add origin https://github.com/<user>/sse-chatbot.git
git branch -M main
git push -u origin main
```

## ⚠️ ข้อควรรู้: Render free tier "หลับ"
Free web service จะ **หลับหลังไม่มีคนใช้ ~15 นาที** ครั้งถัดไปที่มีคนเข้า จะ cold start ~30-50 วินาที
(ข้อความแรกจะช้า) แก้ได้โดยตั้ง uptime monitor ฟรี (เช่น cron-job.org / UptimeRobot)
ให้ ping `https://<your-url>/health` ทุก 10 นาที เพื่อให้เซิร์ฟเวอร์ตื่นตลอด

## ความปลอดภัย
- **อย่า commit API key** ลงไฟล์ — ใช้ env var `GEMINI_API_KEY` เท่านั้น (`.gitignore` กันไฟล์ลับไว้แล้ว)
- ตั้ง `ALLOWED_ORIGIN` เป็น domain เว็บจริง เพื่อกันคนอื่นยืม backend ไปใช้
