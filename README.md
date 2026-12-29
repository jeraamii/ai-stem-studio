# StemFlow AI

A sequencer-grade AI stem separator, backing-track generator, and multitrack web mixer built with **Streamlit**, **FastAPI**, **Demucs**, and **RoFormer** models. Designed with a lightweight hybrid architecture that pairs a Streamlit web interface with a GPU-accelerated Google Colab backend and Google Drive storage.

---

## Features

### 1. Studio-Grade Stem Separation
- **6-Stem or 4-Stem Separation:** Splits MP3, WAV, or M4A audio into **Vocals, Drums, Bass, Guitar, Piano, and Other** using `htdemucs_6s` (or standard 4-stem `htdemucs`).
- **6-Piece Drum Kit Splitting:** Isolates **Kick, Snare, Toms, Hi-Hat, Ride, and Crash** from the drum stem using `MDX23C-DrumSep`.
- **Clean No-Vocals (Instrumental):** Dedicated vocal removal via **BS-RoFormer (FP16)** for minimal bleed, with an optional fast FFmpeg sum mode.
- **Lead vs. Backing Vocals + Live Backing Track:** Separates `lead_vocals` and `backing_vocals` using **Mel-Band RoFormer Karaoke**, and automatically bounces `no_lead_vocals` (a stage-ready backing track that keeps vocal harmonies intact).

### 2. Drum-Safe Key Transpose & Tempo Shift
- **Independent Tonal Pitch Shifting:** Powered by **Rubberband** with formant preservation on vocals. When transposing keys (`-6` to `+6` semitones), all drum stems remain 100% untouched to preserve transient punch and cymbal clarity.
- **Auto-Synced Tempo Shifting (`-20%` to `+20%`):** Automatically scales all stems, click tracks, voice cues, chord charts, and MIDI files to match the new BPM.

### 3. Sequencer, IEM Guide & DAW Assets
- **True-Downbeat Accented Click & Count-In:** Generates a 44.1 kHz accented click track locked to Beat 1, with an optional synchronized 1-bar count-in across all stems and MIDI.
- **Auto-Section Detection & Voice Cue Guide:** Detects musical sections (`Intro`, `Verse`, `Chorus`, `Bridge`, `Outro`), embeds them as **DAW Markers** inside `tempo_map.mid`, and renders an IEM voice guide track (`"Chorus... 2, 3, 4"`) placed 1 bar before each transition.
- **Stem-Aware Chord Chart (`chords.txt` + `chords.mid`):** Extracts bar-aligned chords from harmonic stems (`piano + guitar + other`) and detects slash chords (e.g., `C/E`, `G/B`) using the isolated `bass` stem.
- **Drum-to-MIDI (GM Map) & Melody MIDI:** Converts the 6 drum stems into a velocity-sensitive General MIDI `drums.mid` (Channel 10, including High/Mid/Low Toms and Open/Closed Hi-Hat), plus optional melody MIDI extraction via Spotify's `basic-pitch`.

### 4. Stage Bounce, Loudness & Batch Workflow
- **Setlist Loudness Matching (Linked-Gain LUFS):** Measures integrated loudness and applies a uniform gain offset across all stems (default `-14.0 LUFS`) so setlist levels stay consistent without altering the internal mix balance.
- **Live L/R Split Track (`live_split_LR`):** Automatically renders a backup stage track (**Left:** Mono Click + Guide, **Right:** Mono Backing Track) ready for direct phone/iPad playback.
- **Custom Minus-One Tracks:** Optionally export practice mixes excluding specific instruments (`no_drums`, `no_bass`, `no_guitar`, `no_piano`).
- **Batch Setlist Processing & Google Drive Sync:** Queue multiple tracks at once, auto-save organized folders (`stems/`, `midi/`, `chords.txt`, `metadata.json`) directly to `MyDrive/StemFlow_Output`, and cache model weights locally on Colab SSD for faster runs.
- **Web Multitrack Mixer:** Direct streaming from Colab with Web Audio API playback, **Volume / Mute / Solo** controls, smart default muting to prevent doubling, and a **Drive-Only Fast Mode** to skip browser auto-loading.

---

## Architecture

```text
[ Streamlit Frontend ]  <--->  [ Cloudflare Tunnel ]  <--->  [ Google Colab (L4 GPU) ]
  - Batch Upload & UI            - Public HTTPS URL            - FastAPI + Job Queue
  - Chord Chart Viewer           - Zero-config proxy           - Demucs / RoFormer / DrumSep
  - Web Audio Mixer                                            - Rubberband / Edge-TTS / PyLoudNorm
                                                               - Google Drive Auto-Save & Model Cache
```

Separating the UI from the GPU inference server keeps the web app lightweight and responsive while leveraging Colab GPU acceleration and 24-bit WAV internal processing.

---

## Getting Started

### 1. Run the AI Backend (Google Colab)

1. Open a notebook in [Google Colab](https://colab.research.google.com/), set the runtime to **L4 GPU** (recommended) or **T4 GPU**, and mount Google Drive.
2. Install system and Python dependencies:
   ```bash
   !apt-get -qq update && apt-get -qq install -y ffmpeg rubberband-cli espeak-ng
   !pip install -q demucs "audio-separator[gpu]" fastapi uvicorn python-multipart librosa soundfile mido pretty_midi basic-pitch edge-tts pyloudnorm
   !wget -q https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -O cloudflared
   !chmod +x cloudflared
   ```
3. Write `server.py` to the Colab workspace, start the FastAPI server (`uvicorn server:app --host 0.0.0.0 --port 8000`), and expose it via Cloudflare Tunnel:
   ```bash
   ./cloudflared tunnel --url http://localhost:8000
   ```
4. Copy the generated `https://*.trycloudflare.com` URL.

### 2. Run the Frontend Locally (or on Streamlit Cloud)

```bash
git clone https://github.com/USERNAME/NAMA-REPO.git
cd NAMA-REPO
pip install -r requirements.txt
streamlit run app.py
```

Paste your Colab Cloudflare URL into the **Backend Configuration** sidebar, click **Test Backend Connection**, upload one or more tracks, and click **Process**.

---

## Output Structure (Google Drive & ZIP)

```text
MyDrive/StemFlow_Output/<Track Name>/
├── stems/
│   ├── vocals, lead_vocals, backing_vocals, no_lead_vocals, no_vocals
│   ├── drums, kick, snare, toms, hh, ride, crash
│   ├── bass, guitar, piano, other
│   ├── click, guide, live_split_LR
│   └── (optional) no_drums, no_bass, no_guitar, no_piano
├── midi/
│   ├── tempo_map.mid   # Beat-level tempo map + DAW section markers
│   ├── drums.mid       # General MIDI drum map (Channel 10)
│   ├── chords.mid      # Bar-aligned chord voicings
│   └── (optional) bass.mid, guitar.mid, piano.mid, other.mid, vocals.mid
├── chords.txt          # Section-grouped chord chart
└── metadata.json       # BPM, key, LUFS, sections, and processing stats
```

---

## Tech Stack

- **Frontend:** Streamlit, HTML5, CSS3, JavaScript (Web Audio API)
- **Backend:** FastAPI, Uvicorn, Cloudflare Tunnel
- **Separation Models:** Demucs (`htdemucs_6s` / `htdemucs`), BS-RoFormer, Mel-Band RoFormer Karaoke, MDX23C-DrumSep (`audio-separator`)
- **Audio DSP & Sequencer:** FFmpeg, Rubberband, Librosa, SoundFile, PyLoudNorm, Edge-TTS (`espeak-ng` fallback), Mido, PrettyMIDI, Spotify Basic Pitch