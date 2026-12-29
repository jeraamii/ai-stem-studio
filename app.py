import base64
import io
import json
import time
import zipfile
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
                    "add_click": str(add_click).lower(),
                    "extract_midi": str(extract_midi).lower(),
                }
                res = requests.post(f"{api_url}/separate", files=files, data=data, timeout=60)
                res.raise_for_status()
                job_id = res.json()["job_id"]

                # Polling status tiap 3 detik
                while True:
                    st_res = requests.get(f"{api_url}/status/{job_id}", timeout=15)
                    st_res.raise_for_status()
                    info = st_res.json()

                    if info["status"] == "done":
                        status_box.info("Downloading separated stems...")
                        dl_res = requests.get(f"{api_url}/download/{job_id}", timeout=120)
                        dl_res.raise_for_status()
                        st.session_state["zip_bytes"] = dl_res.content
                        st.session_state["track_name"] = uploaded_file.name.rsplit(".", 1)[0]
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

# --- MULTITRACK MIXER (WEB AUDIO API) ---
def render_mixer(stems_dict):
    tracks_payload = []
    order = ["vocals", "drums", "bass", "other", "click"]
    colors = {
        "vocals": "#f43f5e",
        "drums": "#f59e0b",
        "bass": "#3b82f6",
        "other": "#10b981",
        "click": "#a855f7",
    }
    for name in order:
        if name in stems_dict:
            b64 = base64.b64encode(stems_dict[name]["bytes"]).decode("utf-8")
            tracks_payload.append({
                "name": name.upper(),
                "color": colors.get(name, "#64748b"),
                "b64": b64,
                "defaultMuted": (name == "click")
            })

    tracks_json = json.dumps(tracks_payload)
    height = 170 + len(tracks_payload) * 64

    html_code = f"""
    <style>
      body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; background: #0e1117; color: #fafafa; margin: 0; padding: 12px; }}
      .mixer {{ background: #161b22; border: 1px solid #30363d; border-radius: 12px; padding: 16px; }}
      .transport {{ display: flex; align-items: center; gap: 12px; margin-bottom: 16px; }}
      .btn-play {{ background: #238636; color: white; border: none; border-radius: 8px; padding: 10px 20px; font-weight: 600; cursor: pointer; min-width: 95px; }}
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
        <button id="playBtn" class="btn-play" disabled>Loading...</button>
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
        for (const t of TRACKS_DATA) {{
          const bin = atob(t.b64);
          const bytes = new Uint8Array(bin.length);
          for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
          const buf = await ctx.decodeAudioData(bytes.buffer);
          buffers.push(buf);
          if (buf.duration > duration) duration = buf.duration;
        }}
        seekBar.max = duration;
        seekBar.disabled = false;
        playBtn.disabled = false;
        playBtn.textContent = "Play";
        timeDisplay.textContent = `0:00 / ${{fmt(duration)}}`;
      }}

      init();
    </script>
    """
    components.html(html_code, height=height)

# --- DISPLAY RESULTS ---
if "zip_bytes" in st.session_state:
    stems_dict = {}
    midi_dict = {}
    metadata = {}

    with zipfile.ZipFile(io.BytesIO(st.session_state["zip_bytes"])) as zf:
        for fname in zf.namelist():
            if fname == "metadata.json":
                metadata = json.loads(zf.read(fname).decode("utf-8"))
            elif fname.startswith("stems/"):
                base = fname.split("/", 1)[1]
                stem_key = base.rsplit(".", 1)[0]
                ext = base.rsplit(".", 1)[1]
                stems_dict[stem_key] = {"bytes": zf.read(fname), "ext": ext, "fname": base}
            elif fname.startswith("midi/"):
                base = fname.split("/", 1)[1]
                midi_dict[base] = zf.read(fname)

    # Metrics Row: BPM, Key, & Download All
    st.divider()
    c1, c2, c3 = st.columns([1, 1, 2])
    c1.metric("BPM", metadata.get("bpm", "-"))
    c2.metric("Key", metadata.get("key", "-"))
    with c3:
        st.write("")
        st.download_button(
            label="Download All (Stems + MIDI ZIP)",
            data=st.session_state["zip_bytes"],
            file_name=f"{st.session_state['track_name']}_stems.zip",
            mime="application/zip",
            use_container_width=True
        )

    # Multitrack Mixer
    st.subheader("Multitrack Mixer")
    st.caption("Tip: The click track is muted by default. Click 'M' to toggle the metronome.")
    render_mixer(stems_dict)

    # Download Individual Stems & MIDI
    st.subheader("Download Individual Stems")
    cols = st.columns(len(stems_dict))
    for idx, (k, v) in enumerate(stems_dict.items()):
        with cols[idx]:
            st.download_button(
                label=k.capitalize(),
                data=v["bytes"],
                file_name=f"{st.session_state['track_name']}_{v['fname']}",
                mime=f"audio/{v['ext']}",
                use_container_width=True
            )

    if midi_dict:
        st.subheader("Download MIDI (DAW-Ready)")
        mcols = st.columns(len(midi_dict))
        for idx, (mname, mbytes) in enumerate(midi_dict.items()):
            with mcols[idx]:
                st.download_button(
                    label=mname,
                    data=mbytes,
                    file_name=f"{st.session_state['track_name']}_{mname}",
                    mime="audio/midi",
                    use_container_width=True
                )