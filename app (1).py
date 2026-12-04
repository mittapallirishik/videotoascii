import base64
import json
import os
import tempfile

import cv2
import numpy as np
import streamlit as st
import streamlit.components.v1 as components

CHARSETS = {
    "Classic": " .:-=+*#%@",
    "Detailed": " .,:;i1tfLCG08@",
    "Blocks": " ░▒▓█",
    "Binary": " 01",
}

THEMES = {
    "Green on black": ("#33ff66", "#000000"),
    "White on black": ("#ffffff", "#000000"),
    "Black on white": ("#000000", "#ffffff"),
}

PLAYER = """<!doctype html>
<html><body style="margin:0;background:__BG__">
<canvas id="c" style="display:block"></canvas>
<script>
const frames = __DATA__;
const W = __W__, H = __H__, FS = __FS__, FG = "__FG__", BG = "__BG__";
const cv = document.getElementById("c"), ctx = cv.getContext("2d");
ctx.font = FS + "px monospace";
const CW = ctx.measureText("M").width;
cv.width = Math.ceil(W * CW) + 24;
cv.height = H * FS + 24;
ctx.font = FS + "px monospace";
ctx.textBaseline = "top";
const cache = {};
function colors(i) {
  if (!frames[i].c) return null;
  if (!cache[i]) {
    const b = atob(frames[i].c);
    const a = new Uint8Array(b.length);
    for (let k = 0; k < b.length; k++) a[k] = b.charCodeAt(k);
    cache[i] = a;
  }
  return cache[i];
}
function draw(i) {
  ctx.fillStyle = BG;
  ctx.fillRect(0, 0, cv.width, cv.height);
  const rows = frames[i].t.split("\\n"), col = colors(i);
  ctx.fillStyle = FG;
  for (let r = 0; r < rows.length; r++) {
    const row = rows[r];
    for (let c = 0; c < row.length; c++) {
      const ch = row[c];
      if (ch === " ") continue;
      if (col) {
        const p = (r * W + c) * 3;
        ctx.fillStyle = "rgb(" + col[p] + "," + col[p + 1] + "," + col[p + 2] + ")";
      }
      ctx.fillText(ch, 12 + c * CW, 12 + r * FS);
    }
  }
}
let i = 0;
draw(0);
setInterval(() => { i = (i + 1) % frames.length; draw(i); }, __MS__);
</script>
</body></html>"""


def frame_to_ascii(frame, width, chars, invert, use_color, vivid):
    h, w = frame.shape[:2]
    height = max(1, int(width * h / w * 0.5))  # characters are ~2x taller than wide
    small = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    idx = np.rint(gray.astype(np.float32) / 255 * (len(chars) - 1)).astype(int)
    if invert:
        idx = len(chars) - 1 - idx
    lut = np.array(list(chars))
    text = "\n".join("".join(row) for row in lut[idx])

    colors = None
    if use_color:
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB).astype(np.float32)
        if vivid:  # brighten each pixel's color; the character still carries shading
            rgb = rgb * (255.0 / np.maximum(rgb.max(axis=2, keepdims=True), 1.0))
        colors = base64.b64encode(rgb.astype(np.uint8).tobytes()).decode("ascii")
    return {"t": text, "c": colors}


def video_to_frames(path, width, chars, invert, use_color, vivid, target_fps, max_seconds):
    cap = cv2.VideoCapture(path)
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30
    step = max(1, round(src_fps / target_fps))
    limit = int(max_seconds * src_fps)
    frames, i = [], 0
    while i < limit:
        ok, frame = cap.read()
        if not ok:
            break
        if i % step == 0:
            frames.append(frame_to_ascii(frame, width, chars, invert, use_color, vivid))
        i += 1
    cap.release()
    return frames, src_fps / step


def player_html(frames, fps, fg, bg, font_px):
    first = frames[0]["t"].split("\n")
    data = json.dumps(frames).replace("</", "<\\/")
    return (
        PLAYER.replace("__DATA__", data)
        .replace("__W__", str(len(first[0])))
        .replace("__H__", str(len(first)))
        .replace("__FS__", str(font_px))
        .replace("__FG__", fg)
        .replace("__BG__", bg)
        .replace("__MS__", f"{1000 / fps:.1f}")
    )


st.set_page_config(page_title="Video → ASCII", page_icon="🎞️", layout="wide")
st.title("🎞️ Video → ASCII")

with st.sidebar:
    st.header("Settings")
    width = st.slider("Width (characters)", 40, 200, 100, step=10)
    charset = st.selectbox("Character set", list(CHARSETS))
    use_color = st.checkbox("Color", value=True)
    vivid = st.checkbox("Vivid colors", value=True, disabled=not use_color)
    invert = st.checkbox("Invert brightness", value=False)
    fps = st.slider("Frames per second", 5, 30, 12)
    max_seconds = st.slider("Max seconds to convert", 1, 30, 10)
    theme = st.selectbox("Mono colors", list(THEMES), disabled=use_color)

upload = st.file_uploader("Upload a video", type=["mp4", "mov", "avi", "mkv", "webm"])

if upload and st.button("Convert", type="primary"):
    with tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(upload.name)[1]) as tmp:
        tmp.write(upload.read())
        path = tmp.name
    try:
        with st.spinner("Converting..."):
            frames, play_fps = video_to_frames(
                path, width, CHARSETS[charset], invert, use_color, vivid, fps, max_seconds
            )
    finally:
        os.remove(path)
    st.session_state["result"] = (frames, play_fps, use_color)

if "result" in st.session_state:
    frames, play_fps, was_color = st.session_state["result"]
    if not frames:
        st.error("Couldn't read any frames from that video.")
    else:
        fg, bg = ("#ffffff", "#000000") if was_color else THEMES[theme]
        cols = len(frames[0]["t"].split("\n")[0])
        rows = frames[0]["t"].count("\n") + 1
        font_px = max(4, min(14, int(900 / (cols * 0.6))))
        html = player_html(frames, play_fps, fg, bg, font_px)
        st.caption(f"{len(frames)} frames at {play_fps:.1f} fps")
        components.html(html, height=rows * font_px + 40, scrolling=True)
        st.download_button(
            "Download as HTML player",
            data=html,
            file_name="ascii_video.html",
            mime="text/html",
        )
