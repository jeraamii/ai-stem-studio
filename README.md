# StemFlow AI

An AI-powered audio stem separator and multitrack web mixer built with **Streamlit**, **FastAPI**, and **Meta's Demucs**. Designed with a lightweight hybrid architecture that pairs a free Streamlit web interface with a GPU-accelerated backend on Google Colab.

## Features

- **4-Track Stem Separation:** Splits any MP3, WAV, or M4A track into **Vocals, Drums, Bass, and Other** using `htdemucs`.
- **Web Multitrack Mixer:** Synchronized playback powered by the Web Audio API with individual **Volume, Mute (M), and Solo (S)** controls plus a shared seek bar.
- **BPM and Key Detection:** Automatic tempo and musical key estimation using `librosa` and Krumhansl-Schmuckler tonal profiles.
- **Smart Click Track:** Automatically generates a beat-synced metronome track directly inside the mixer.
- **Audio-to-MIDI Extraction:** Converts separated stems (Bass, Vocals, Other) into downloadable `.mid` files using Spotify's `basic-pitch`, ready to drag into any DAW (Logic Pro, Ableton, FL Studio).
- **Flexible Export:** Download individual stems, MIDI files, or all assets bundled in a single ZIP archive (MP3 or WAV).

## Architecture

```text
[ Streamlit Frontend ]  <--->  [ Cloudflare Tunnel ]  <--->  [ Google Colab (T4 GPU) ]
  - File Upload & UI             - Public HTTPS URL            - FastAPI Server
  - Web Audio Mixer              - Zero-config proxy           - Demucs + Librosa + Basic Pitch
```

Separating the UI from the ML inference server keeps the web app lightweight and prevents out-of-memory errors on free-tier hosting while leveraging free GPU acceleration for audio processing.

## Getting Started

### 1. Run the AI Backend (Google Colab)

1. Open a new notebook in [Google Colab](https://colab.research.google.com/) and set the runtime to **T4 GPU**.
2. Install dependencies:
   ```bash
   !pip install -q demucs fastapi uvicorn python-multipart librosa soundfile basic-pitch
   !wget -q https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -O cloudflared
   !chmod +x cloudflared
   ```
3. Start the FastAPI server (`server.py`) and expose port `8000` via Cloudflare Tunnel:
   ```bash
   ./cloudflared tunnel --url http://localhost:8000
   ```
4. Copy the generated `https://*.trycloudflare.com` URL.

### 2. Run the Frontend Locally

```bash
git clone https://github.com/USERNAME/NAMA-REPO.git
cd NAMA-REPO
pip install -r requirements.txt
streamlit run app.py
```

Paste your Colab Cloudflare URL into the **Backend Config** sidebar, upload a song, and start processing.

## Tech Stack

- **Frontend:** Streamlit, HTML5, CSS3, JavaScript (Web Audio API)
- **Backend:** FastAPI, Uvicorn, Cloudflare Tunnel
- **Audio and ML:** Demucs (`htdemucs`), Librosa, SoundFile, Spotify Basic Pitch, FFmpeg