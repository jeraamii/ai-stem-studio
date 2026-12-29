import json
import time
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(page_title="StemFlow AI", layout="wide")
st.title("StemFlow AI")
st.caption("Sequencer-Grade Stem Separator • Live Backing Track • Drum GM MIDI • Accented Click & Tempo Map")

if "loaded_mixers" not in st.session_state:
    st.session_state["loaded_mixers"] = set()

    def format_duration(seconds):
        if seconds is None or seconds == "-":
            return "-"
        total = int(round(float(seconds)))
        mins, secs = divmod(total, 60)
        return f"{mins}m {secs:02d}s" if mins > 0 else f"{secs}s"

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

    no_vocals_label = st.selectbox(
        "Auto No-Vocals (Instrumental)",
        ["Clean (BS-RoFormer FP16)", "Fast (FFmpeg Sum ~3s)", "Off"],
        index=0
    )
    if no_vocals_label.startswith("Clean"):
        no_vocals_mode = "clean"
    elif no_vocals_label.startswith("Fast"):
        no_vocals_mode = "fast"
    else:
        no_vocals_mode = "off"

    split_lead_backing = st.checkbox(
        "Split Lead vs Backing Vocals (+ Live Backing Track)",
        value=False,
        help="Generates lead_vocals, backing_vocals, and no_lead_vocals (stage-ready backing track keeping harmonies intact)."
    )

    st.divider()
    st.subheader("Sequencer & DAW Outputs")
    add_click = st.checkbox("Generate 44.1 kHz Accented Click + Tempo Map", value=True)
    add_count_in = st.checkbox(
        "Add 1-Bar Count-In (Syncs all stems & MIDI)",
        value=False,
        disabled=not add_click
    )
    extract_drum_midi = st.checkbox(
        "Extract Drum-to-MIDI (GM Map -> drums.mid)",
        value=True,
        disabled=not split_drums,
        help="Converts 6 drum stems into a single drums.mid file (Channel 10, velocity, high/mid/low toms, open/closed HH). ~2s."
    )
    extract_midi = st.checkbox(
        "Extract Melody MIDI (Bass, Guitar, Piano, Other, Vocals)",
        value=False,
        help="Adds ~25-45 seconds per track on L4 GPU."
    )

    st.divider()
    st.subheader("Workflow & Storage")
    skip_mixer_autoload = st.checkbox(
        "Drive-Only Fast Mode (Skip Mixer Auto-Load)",
        value=False,
        help="Skip automatically loading stems into the browser mixer; you can still load the mixer manually per track."
    )
    save_zip_to_drive = st.checkbox(
        "Also save duplicate .ZIP to Google Drive",
        value=False,
        help="Raw stems/ and midi/ folders are already saved to Drive. Keep unchecked to save Drive storage."
    )

    if st.button("Test Backend Connection", use_container_width=True):
        if not api_url:
            st.warning("Please enter the Colab API URL first.")
        else:
            try:
                r = requests.get(f"{api_url}/health", timeout=5)
                if r.status_code == 200:
                    h = r.json()
                    drive_txt = "Drive mounted" if h.get("drive_mounted") else "Drive NOT mounted"
                    pf = h.get("perf_flags", {})
                    fp16_txt = "FP16 ON" if pf.get("autocast") else "FP16 default"
                    st.success(f"Connected ({drive_txt} • {fp16_txt}).")
                else:
                    st.error(f"Connection failed (Status: {r.status_code}).")
            except Exception as e:
                st.error(f"Connection error: {e}")

# --- UPLOAD & BATCH PROCESS ---
uploaded_files = st.file_uploader(
    "Upload audio file(s) — supports single track or full setlist (MP3 / WAV / M4A)",
    type=["mp3", "wav", "m4a"],
    accept_multiple_files=True
)

if uploaded_files:
    btn_label = f"Process {len(uploaded_files)} Track{'s' if len(uploaded_files) > 1 else ''}"
    if st.button(btn_label, type="primary", use_container_width=True):
        if not api_url:
            st.error("Please paste your Cloudflare URL from Colab in the left sidebar.")
        else:
            status_box = st.empty()
            batch_jobs = []
            try:
                for idx, uf in enumerate(uploaded_files, start=1):
                    status_box.info(f"Uploading ({idx}/{len(uploaded_files)}): {uf.name}...")
                    files = {"file": (uf.name, uf.getvalue(), uf.type)}
                    data = {
                        "audio_format": audio_format,
                        "model_name": model_name,
                        "split_drums": str(split_drums).lower(),
                        "no_vocals_mode": no_vocals_mode,
                        "split_lead_backing": str(split_lead_backing).lower(),
                        "add_click": str(add_click).lower(),
                        "add_count_in": str(add_count_in and add_click).lower(),
                        "extract_drum_midi": str(extract_drum_midi and split_drums).lower(),
                        "extract_midi": str(extract_midi).lower(),
                        "save_zip_to_drive": str(save_zip_to_drive).lower(),
                    }
                    res = requests.post(f"{api_url}/separate", files=files, data=data, timeout=120)
                    res.raise_for_status()
                    batch_jobs.append({
                        "job_id": res.json()["job_id"],
                        "track_name": uf.name.rsplit(".", 1)[0],
                        "status": "queued",
                        "stage": "Queued (waiting for GPU)...",
                    })

                completed_results = []
                failed_jobs = []

                while True:
                    all_finished = True
                    lines = []
                    for job in batch_jobs:
                        if job["status"] not in ("done", "error"):
                            st_res = requests.get(f"{api_url}/status/{job['job_id']}", timeout=15)
                            st_res.raise_for_status()
                            info = st_res.json()
                            job["status"] = info["status"]
                            job["stage"] = info.get("stage", "")
                            if info["status"] == "done":
                                meta_done = info.get("metadata", {})
                                if "process_seconds" in meta_done:
                                    job["stage"] = f"Completed in {format_duration(meta_done['process_seconds'])}"
                                completed_results.append({
                                    "job_id": job["job_id"],
                                    "api_url": api_url,
                                    "track_name": job["track_name"],
                                    "metadata": info.get("metadata", {}),
                                    "stems": info.get("stems", []),
                                    "midi": info.get("midi", []),
                                    "warnings": info.get("warnings", []),
                                    "saved_to_drive": info.get("saved_to_drive", False),
                                })
                            elif info["status"] == "error":
                                job["error"] = info.get("error", "Unknown error")
                                failed_jobs.append(job)
                            else:
                                all_finished = False

                        icon = "✅" if job["status"] == "done" else ("❌" if job["status"] == "error" else "⏳")
                        detail = job.get("error") if job["status"] == "error" else job["stage"]
                        lines.append(f"{icon} **{job['track_name']}** — {detail}")

                    status_box.markdown("\n\n".join(lines))
                    if all_finished:
                        break
                    time.sleep(3)

                if completed_results:
                    st.session_state["results"] = completed_results
                    st.session_state["loaded_mixers"] = set()
                    st.session_state["skip_mixer_autoload"] = skip_mixer_autoload
                    track_word = "track" if len(batch_jobs) == 1 else "tracks"
                    st.success(f"Completed {len(completed_results)}/{len(batch_jobs)} {track_word}.")
                for fj in failed_jobs:
                    st.error(f"Failed to process {fj['track_name']}: {fj.get('error')}")

            except Exception as e:
                status_box.error(f"An error occurred: {e}")

# --- MULTITRACK MIXER (DIRECT STREAM FROM COLAB) ---
def render_mixer(base_url, job_id, stems_list):
    order = [
        "vocals", "lead_vocals", "backing_vocals", "no_lead_vocals", "no_vocals",
        "guitar", "piano", "bass", "other",
        "drums", "kick", "snare", "toms", "hh", "ride", "crash", "click"
    ]
    colors = {
        "vocals": "#f43f5e", "lead_vocals": "#fb7185", "backing_vocals": "#fda4af",
        "no_lead_vocals": "#cbd5e1", "no_vocals": "#94a3b8",
        "guitar": "#ec4899", "piano": "#06b6d4", "bass": "#3b82f6", "other": "#10b981",
        "drums": "#f59e0b", "kick": "#ef4444", "snare": "#f97316", "toms": "#eab308",
        "hh": "#84cc16", "ride": "#14b8a6", "crash": "#6366f1", "click": "#a855f7",
    }
    stem_map = {f.rsplit(".", 1)[0]: f for f in stems_list}
    has_split_drums = "kick" in stem_map
    has_split_vocals = "lead_vocals" in stem_map
    tracks_payload = []
    for name in order:
        if name in stem_map:
            default_muted = (
                (name in ["click", "no_vocals", "no_lead_vocals"])
                or (name == "drums" and has_split_drums)
                or (name == "vocals" and has_split_vocals)
            )
            tracks_payload.append({
                "name": name.replace("_", " ").upper(),
                "color": colors.get(name, "#64748b"),
                "url": f"{base_url}/file/{job_id}/stems/{stem_map[name]}",
                "defaultMuted": default_muted,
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
      .track-name {{ width: 125px; font-weight: 700; font-size: 12px; letter-spacing: 0.4px; }}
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
if "results" in st.session_state and st.session_state["results"]:
    results = st.session_state["results"]
    st.divider()

    if len(results) > 1:
        track_names = [r["track_name"] for r in results]
        selected_idx = st.selectbox(
            "Select Track",
            range(len(results)),
            format_func=lambda i: track_names[i]
        )
        res = results[selected_idx]
    else:
        res = results[0]

    base = res["api_url"]
    jid = res["job_id"]
    meta = res["metadata"]

    if res.get("saved_to_drive"):
        st.caption(f"Saved to Google Drive: `MyDrive/StemFlow_Output/{res['track_name']}`")

    for w in res.get("warnings", []):
        st.warning(w)

    c1, c2, c3, c4, c5 = st.columns([1, 1, 1, 1, 2])
    c1.metric("BPM", meta.get("bpm", "-"))
    c2.metric("Key", meta.get("key", "-"))
    c3.metric("Count-In", f"+{meta.get('count_in_seconds', 0)}s" if meta.get("count_in_added") else "Off")
    c4.metric("Time", format_duration(meta.get("process_seconds")))
    with c5:
        st.write("")
        st.link_button(
            "Download All (Stems + MIDI ZIP)",
            f"{base}/download/{jid}",
            use_container_width=True
        )

    st.subheader("Multitrack Mixer")
    should_skip = st.session_state.get("skip_mixer_autoload", False)
    if should_skip and jid not in st.session_state["loaded_mixers"]:
        st.info("Drive-Only Fast Mode is enabled — mixer auto-load is skipped to save time.")
        if st.button("Load Multitrack Mixer for this Track", key=f"load_mx_{jid}"):
            st.session_state["loaded_mixers"].add(jid)
            st.rerun()
    else:
        st.caption("Tip: Click, No Vocals, No Lead Vocals, and full Drums/Vocals (when split) are muted by default to prevent doubling.")
        render_mixer(base, jid, res["stems"])

    st.subheader("Download Individual Stems")
    cols = st.columns(4)
    for idx, fname in enumerate(res["stems"]):
        label = fname.rsplit(".", 1)[0].replace("_", " ").title()
        with cols[idx % 4]:
            st.link_button(label, f"{base}/file/{jid}/stems/{fname}", use_container_width=True)

    if res["midi"]:
        st.subheader("Download MIDI (DAW-Ready)")
        mcols = st.columns(4)
        for idx, mname in enumerate(res["midi"]):
            with mcols[idx % 4]:
                st.link_button(mname, f"{base}/file/{jid}/midi/{mname}", use_container_width=True)