# J.A.R.V.I.S. — Hybrid Windows & YouTube AI Agent

Windows लैपटॉप के लिए एक **Hybrid AI एजेंट** जो **Gemini API (cloud)** और **Ollama (offline local)** दोनों को जोड़ता है — Hindi + English वॉइस, लैपटॉप कंट्रोल, और YouTube चैनल ड्राफ्ट/ऑटोमेशन के साथ।

## Features (क्या-क्या है)
- **Hybrid Brain (`auto` / `gemini` / `ollama`):**
  - Cloud: `google-genai` Interactions API (`gemini-helium` default, `gemini-4-neon` long scripts/planning).
  - Offline: Local Ollama REST API (`/api/chat` with native tool calling & automatic fallback).
  - Fallback Built-in Commands: बिना API key या Ollama के भी `system status`, `screenshot`, `open youtube`, `open notepad`, `list reminders`, `youtube queue` सीधे चलते हैं।
- **Windows Laptop Control:** Apps खोलना, वेबसाइट खोलना, फ़ाइलें ढूँढना/पढ़ना, नोट्स लिखना, स्क्रीनशॉट, वॉल्यूम कंट्रोल, और live CPU/RAM/Disk/Battery टेलीमेट्री।
- **YouTube Studio Automation:**
  - **Offline Draft Mode (ready right now):** स्क्रिप्ट, SEO टाइटल, डिस्क्रिप्शन, टैग्स, थंबनेल प्रॉम्प्ट और शेड्यूल `data/youtube_drafts/` + क्यू में सेव करता है।
  - **Live YouTube Data API v3 (OAuth setup के बाद):** चैनल स्टैट्स, वीडियो लिस्ट, सर्च और शेड्यूल्ड/प्राइवेट वीडियो अपलोड।
- **Safety Gate:** `run_powershell`, `delete_file`, `lock_screen`, और `yt_upload_video` बिना आपकी मंजूरी (**Approve** बटन या `/approve <id>`) के कभी नहीं चलते।
- **J.A.R.V.I.S. HUD Dashboard (`http://127.0.0.1:8765`):** डार्क साई-फाई UI, Chrome/Edge में बिल्ट-इन **Hindi (`hi-IN`) / English (`en-IN`) वॉइस इनपुट और आउटपुट**, live mode स्विच, YouTube Draft Studio, और approval कार्ड्स।

## Quick Start (3 Steps)

1. **Setup चलाएँ (PowerShell):**
   ```powershell
   .\scripts\setup_jarvis.ps1
   ```
2. **Dashboard चालू करें:**
   Double-click `scripts\start_jarvis.bat` (या `python -m jarvis.server`)।
   CLI के लिए: `scripts\start_cli.bat` (या `python -m jarvis.cli`)।
3. **Optional Brains & YouTube जोड़ें:**
   - **Gemini API:** `.env` खोलें और `GEMINI_API_KEY=` में अपनी key डालें (`https://aistudio.google.com/apikey`)।
   - **Offline Ollama:** `.\scripts\install_ollama.ps1` चलाएँ (लगभग ~4.7 GB डाउनलोड `qwen2.5:7b` के लिए; हल्के मॉडल के लिए `-Model llama3.2:3b` पास करें)।
   - **YouTube Data API v3:** Google Cloud Console → YouTube Data API v3 enable → OAuth Desktop Client JSON डाउनलोड करके `config\youtube_client_secret.json` नाम से सेव करें। पहली बार चैनल कॉल करने पर ब्राउज़र में लॉगिन पूछेगा। (सुरक्षा के लिए अपलोड डिफ़ॉल्ट `private` रहता है।)

## Run Tests
```powershell
python -m unittest discover -s tests -v
```
