import json
import time
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="StemFlow AI", layout="wide")
st.title("StemFlow AI")
st.caption("Stem Separator • Multitrack Mixer • BPM & Key Detection • Audio-to-MIDI")

# --- SIDEBAR ---
with st.sidebar:
    st.header("Backend Configuration")
    api_url = st.text_input(
        "Colab API URL",
        placeholder="https://xxxx.trycloudflare.com"
    ).rstrip("/")

    audio_format = st.radio("Output Format", ["mp3", "wav"], index=0)
    model_choice = st.radio(
        "Stem Mode",
        ["6 Stems (+ Guitar & Piano)", "4 Stems (Standard)"],
        index=0
    )
    model_name = "htdemucs_6s" if "6 Stems" in model_choice else "htdemucs"
    split_drums = st.checkbox("Split Drum Kit (Kick, Snare, Toms, HH, Ride, Crash)", value=True)
    add_click = st.checkbox("Generate Smart Click Track", value=True)
    extract_midi = st.checkbox(
        "Extract MIDI (Bass, Other, Vocals)",
        value=False,
        help="Adds approximately 20-40 seconds to processing time."
    )

    if st.button("Test Backend Connection", use_container_width=True):
        if not api_url:
            st.warning("Please enter the Colab API URL first.")
        else:
            try:
                r = requests.get(f"{api_url}/health", timeout=5)
                if r.status_code == 200:
                    st.success("Connected to Colab backend.")
                else:
                    st.error(f"Connection failed (Status: {r.status_code}).")
            except Exception as e:
                st.error(f"Connection error: {e}")

# --- UPLOAD & PROCESS ---
uploaded_file = st.file_uploader("Upload audio file (MP3 / WAV / M4A)", type=["mp3", "wav", "m4a"])

if uploaded_file is not None:
    if st.button("Process Track", type="primary", use_container_width=True):
        if not api_url:
            st.error("Please paste your Cloudflare URL from Colab in the left sidebar.")
        else:
            status_box = st.empty()
            try:
                status_box.info("Uploading audio to Colab backend...")
                files = {"file": (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type)}
                data = {
                    "audio_format": audio_format,
                    "model_name": model_name,
                    "split_drums": str(split_drums).lower(),
                    "add_click": str(add_click).lower(),
                    "extract_midi": str(extract_midi).lower(),
                }
                res = requests.post(f"{api_url}/separate", files=files, data=data, timeout=60)
                res.raise_for_status()
                job_id = res.json()["job_id"]

                while True:
                    st_res = requests.get(f"{api_url}/status/{job_id}", timeout=15)
                    st_res.raise_for_status()
                    info = st_res.json()

                    if info["status"] == "done":
                        st.session_state["result"] = {
                            "job_id": job_id,
                            "api_url": api_url,
                            "track_name": uploaded_file.name.rsplit(".", 1)[0],
                            "metadata": info.get("metadata", {}),
                            "stems": info.get("stems", []),
                            "midi": info.get("midi", []),
                        }
                        status_box.success("Processing complete. Mixer is ready.")
                        break
                    elif info["status"] == "error":
                        status_box.error(f"Backend error: {info.get('error')}")
                        break
                    else:
                        status_box.info(f"Processing on Colab GPU: {info.get('stage')}")
                        time.sleep(3)
            except Exception as e:
                status_box.error(f"An error occurred: {e}")

# --- MULTITRACK MIXER (DIRECT STREAM FROM COLAB) ---
def render_mixer(base_url, job_id, stems_list):
    order = ["vocals", "guitar", "piano", "bass", "other", "drums", "kick", "snare", "toms", "hh", "ride", "crash", "click"]
    colors = {
        "vocals": "#f43f5e", "guitar": "#ec4899", "piano": "#06b6d4",
        "bass": "#3b82f6", "other": "#10b981", "drums": "#f59e0b",
        "kick": "#ef4444", "snare": "#f97316", "toms": "#eab308",
        "hh": "#84cc16", "ride": "#14b8a6", "crash": "#6366f1",
        "click": "#a855f7",
    }
    stem_map = {f.rsplit(".", 1)[0]: f for f in stems_list}
    has_split_drums = "kick" in stem_map
    tracks_payload = []
    for name in order:
        if name in stem_map:
            tracks_payload.append({
                "name": name.upper(),
                "color": colors.get(name, "#64748b"),
                "url": f"{base_url}/file/{job_id}/stems/{stem_map[name]}",
                "defaultMuted": (name == "click") or (name == "drums" and has_split_drums)
            })

    tracks_json = json.dumps(tracks_payload)
    height = 175 + len(tracks_payload) * 64

    html_code = f"""
    <style>
      body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; background: #0e1117; color: #fafafa; margin: 0; padding: 12px; }}
      .mixer {{ background: #161b22; border: 1px solid #30363d; border-radius: 12px; padding: 16px; }}
      .transport {{ display: flex; align-items: center; gap: 12px; margin-bottom: 16px; }}
      .btn-play {{ background: #238636; color: white; border: none; border-radius: 8px; padding: 10px 20px; font-weight: 600; cursor: pointer; min-width: 110px; }}
      .btn-play:disabled {{ background: #30363d; cursor: not-allowed; }}
      .seek {{ flex: 1; accent-color: #58a6ff; cursor: pointer; }}
      .time {{ font-family: monospace; font-size: 13px; color: #8b949e; min-width: 95px; text-align: right; }}
      .track {{ display: flex; align-items: center; gap: 12px; padding: 10px 12px; background: #0d1117; border-radius: 8px; margin-bottom: 8px; border-left: 4px solid #58a6ff; }}
      .track-name {{ width: 80px; font-weight: 700; font-size: 13px; letter-spacing: 0.5px; }}
      .btn-ms {{ width: 32px; height: 32px; border-radius: 6px; border: 1px solid #30363d; background: #21262d; color: #c9d1d9; font-weight: 700; cursor: pointer; }}
      .btn-ms.mute-on {{ background: #da3633; color: white; border-color: #da3633; }}
      .btn-ms.solo-on {{ background: #d29922; color: black; border-color: #d29922; }}
      .vol {{ flex: 1; accent-color: #58a6ff; cursor: pointer; }}
      .vol-val {{ width: 42px; text-align: right; font-family: monospace; font-size: 12px; color: #8b949e; }}
    </style>

    <div class="mixer">
      <div class="transport">
        <button id="playBtn" class="btn-play" disabled>Loading 0/{len(tracks_payload)}...</button>
        <input id="seekBar" class="seek" type="range" min="0" max="100" value="0" step="0.1" disabled />
        <div id="timeDisplay" class="time">0:00 / 0:00</div>
      </div>
      <div id="tracksContainer"></div>
    </div>

    <script>
      const TRACKS_DATA = {tracks_json};
      const AudioContext = window.AudioContext || window.webkitAudioContext;
      let ctx = new AudioContext();
      let buffers = [];
      let sources = [];
      let gains = [];
      let state = TRACKS_DATA.map(t => ({{ vol: 1.0, muted: t.defaultMuted, solo: false }}));
      let isPlaying = false;
      let startTime = 0;
      let pauseOffset = 0;
      let duration = 0;
      let rafId = null;

      const playBtn = document.getElementById("playBtn");
      const seekBar = document.getElementById("seekBar");
      const timeDisplay = document.getElementById("timeDisplay");
      const container = document.getElementById("tracksContainer");

      function fmt(sec) {{
        const m = Math.floor(sec / 60);
        const s = Math.floor(sec % 60).toString().padStart(2, "0");
        return `${{m}}:${{s}}`;
      }}

      function updateGains() {{
        const anySolo = state.some(s => s.solo);
        state.forEach((s, i) => {{
          if (!gains[i]) return;
          const active = anySolo ? s.solo : !s.muted;
          gains[i].gain.value = active ? s.vol : 0;
        }});
      }}

      function buildUI() {{
        container.innerHTML = "";
        TRACKS_DATA.forEach((t, i) => {{
          const row = document.createElement("div");
          row.className = "track";
          row.style.borderLeftColor = t.color;
          row.innerHTML = `
            <div class="track-name">${{t.name}}</div>
            <button class="btn-ms ${{state[i].muted ? 'mute-on' : ''}}" id="m-${{i}}">M</button>
            <button class="btn-ms" id="s-${{i}}">S</button>
            <input class="vol" type="range" min="0" max="1.2" step="0.01" value="1" id="v-${{i}}" />
            <div class="vol-val" id="vv-${{i}}">100%</div>
          `;
          container.appendChild(row);

          document.getElementById(`m-${{i}}`).onclick = (e) => {{
            state[i].muted = !state[i].muted;
            e.target.classList.toggle("mute-on", state[i].muted);
            updateGains();
          }};
          document.getElementById(`s-${{i}}`).onclick = (e) => {{
            state[i].solo = !state[i].solo;
            e.target.classList.toggle("solo-on", state[i].solo);
            updateGains();
          }};
          document.getElementById(`v-${{i}}`).oninput = (e) => {{
            state[i].vol = parseFloat(e.target.value);
            document.getElementById(`vv-${{i}}`).textContent = Math.round(state[i].vol * 100) + "%";
            updateGains();
          }};
        }});
      }}

      function stopSources() {{
        sources.forEach(src => {{ try {{ src.stop(); }} catch(e) {{}} }});
        sources = [];
        gains = [];
        cancelAnimationFrame(rafId);
      }}

      function startPlayback(offset) {{
        stopSources();
        if (ctx.state === "suspended") ctx.resume();
        startTime = ctx.currentTime - offset;
        buffers.forEach((buf, i) => {{
          const src = ctx.createBufferSource();
          src.buffer = buf;
          const g = ctx.createGain();
          src.connect(g);
          g.connect(ctx.destination);
          src.start(0, offset);
          sources.push(src);
          gains.push(g);
        }});
        updateGains();
        isPlaying = true;
        playBtn.textContent = "Pause";
        tick();
      }}

      function tick() {{
        if (!isPlaying) return;
        const cur = ctx.currentTime - startTime;
        if (cur >= duration) {{
          stopSources();
          isPlaying = false;
          pauseOffset = 0;
          seekBar.value = 0;
          playBtn.textContent = "Play";
          timeDisplay.textContent = `0:00 / ${{fmt(duration)}}`;
          return;
        }}
        seekBar.value = cur;
        timeDisplay.textContent = `${{fmt(cur)}} / ${{fmt(duration)}}`;
        rafId = requestAnimationFrame(tick);
      }}

      playBtn.onclick = () => {{
        if (isPlaying) {{
          pauseOffset = ctx.currentTime - startTime;
          stopSources();
          isPlaying = false;
          playBtn.textContent = "Play";
        }} else {{
          startPlayback(pauseOffset);
        }}
      }};

      seekBar.oninput = () => {{
        const target = parseFloat(seekBar.value);
        pauseOffset = target;
        timeDisplay.textContent = `${{fmt(target)}} / ${{fmt(duration)}}`;
        if (isPlaying) startPlayback(target);
      }};

      async function init() {{
        buildUI();
        try {{
          for (let i = 0; i < TRACKS_DATA.length; i++) {{
            const t = TRACKS_DATA[i];
            playBtn.textContent = `Loading ${{i + 1}}/${{TRACKS_DATA.length}}...`;
            const resp = await fetch(t.url, {{ mode: "cors" }});
            if (!resp.ok) throw new Error(`HTTP ${{resp.status}} on ${{t.name}}`);
            const arr = await resp.arrayBuffer();
            const buf = await ctx.decodeAudioData(arr);
            buffers.push(buf);
            if (buf.duration > duration) duration = buf.duration;
          }}
          seekBar.max = duration;
          seekBar.disabled = false;
          playBtn.disabled = false;
          playBtn.textContent = "Play";
          timeDisplay.textContent = `0:00 / ${{fmt(duration)}}`;
        }} catch (err) {{
          playBtn.textContent = "Load Error";
          timeDisplay.textContent = err.message;
          console.error("Mixer load error:", err);
        }}
      }}

      init();
    </script>
    """
    components.html(html_code, height=height)

# --- DISPLAY RESULTS ---
if "result" in st.session_state:
    res = st.session_state["result"]
    base = res["api_url"]
    jid = res["job_id"]
    meta = res["metadata"]

    st.divider()
    c1, c2, c3 = st.columns([1, 1, 2])
    c1.metric("BPM", meta.get("bpm", "-"))
    c2.metric("Key", meta.get("key", "-"))
    with c3:
        st.write("")
        st.link_button(
            "Download All (Stems + MIDI ZIP)",
            f"{base}/download/{jid}",
            use_container_width=True
        )

    st.subheader("Multitrack Mixer")
    st.caption("Tip: The click track is muted by default. Click 'M' to toggle the metronome.")
    render_mixer(base, jid, res["stems"])

    st.subheader("Download Individual Stems")
    cols = st.columns(4)
    for idx, fname in enumerate(res["stems"]):
        label = fname.rsplit(".", 1)[0].capitalize()
        with cols[idx % 4]:
            st.link_button(label, f"{base}/file/{jid}/stems/{fname}", use_container_width=True)

    if res["midi"]:
        st.subheader("Download MIDI (DAW-Ready)")
        mcols = st.columns(len(res["midi"]))
        for idx, mname in enumerate(res["midi"]):
            with mcols[idx]:
                st.link_button(mname, f"{base}/file/{jid}/midi/{mname}", use_container_width=True)