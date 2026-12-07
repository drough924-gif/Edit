#!/bin/bash
# Video editing toolkit for the Edit repo. Each step is allowed to fail without blocking the session.
export DEBIAN_FRONTEND=noninteractive
export PATH="$HOME/.local/bin:$PATH"
export UV_TORCH_BACKEND=cpu
apt-get update -qq || true
apt-get install -y -qq --no-install-recommends sox libsox-fmt-all imagemagick mediainfo xz-utils \
  libcairo2-dev libpango1.0-dev pkg-config dvisvgm texlive-latex-base texlive-latex-extra \
  texlive-fonts-recommended texlive-science fonts-noto-core fonts-noto-color-emoji fonts-liberation \
  libgl1 libegl1 libxi6 libxkbcommon0 libsm6 libxrender1 libxxf86vm1 libxfixes3 libgomp1 || true
# Blender 5.3 (headless renders)
if [ ! -x /opt/blender-5.3.0-linux-x64/blender ]; then
  curl -sSL https://download.blender.org/release/Blender5.3/blender-5.3.0-linux-x64.tar.xz | tar -xJ -C /opt || true
fi
ln -sf /opt/blender-5.3.0-linux-x64/blender /usr/local/bin/blender
# Command-line editing tools, each in its own uv environment
uv tool install -q yt-dlp || true
uv tool install -q auto-editor || true
uv tool install -q "scenedetect[opencv-headless]" || true
uv tool install -q whisper-ctranslate2 || true
uv tool install -q "rembg[cpu,cli]" || true
uv tool install -q "earshot[mcp] @ git+https://github.com/Leonxlnx/earshot" || true
uv tool install -q demucs --with numpy --with soundfile --torch-backend cpu || true
uv tool install -q manim || true
for t in yt-dlp auto-editor scenedetect whisper-ctranslate2 rembg earshot demucs manim; do
  [ -e "$HOME/.local/bin/$t" ] && ln -sf "$HOME/.local/bin/$t" /usr/local/bin/$t
done
# Warm the MCP servers that .mcp.json starts with uvx, so the first session connects fast
uvx --from kinocut==2.2.0 kino --help >/dev/null 2>&1 || true
uvx --from "claudetube[mcp]" --with "mcp<2" claudetube --help >/dev/null 2>&1 || true
uvx fcp-mcp-server --help >/dev/null 2>&1 || true
# Claude Code plugins declared in Edit/.claude/settings.json
if [ -f Edit/.claude/settings.json ]; then
  cd Edit
  python3 -c 'import json;d=json.load(open(".claude/settings.json"))
for n,m in d["extraKnownMarketplaces"].items(): print(m["source"]["repo"], n, " ".join(m["source"].get("sparsePaths",[])))' |
  while read -r repo name sparse; do
    if [ -n "$sparse" ]; then claude plugin marketplace add "$repo" --scope project --sparse "$sparse" || true
    else claude plugin marketplace add "$repo" --scope project || true; fi
  done
  python3 -c 'import json;print("\n".join(json.load(open(".claude/settings.json"))["enabledPlugins"]))' |
  while read -r p; do claude plugin install "$p" --scope project || true; done
  cd ..
fi
# /watch: use WhisperX's bundled Pyannote voice detector (Silero needs a github.com page this sandbox blocks)
for f in "$HOME"/.claude/plugins/cache/claude-video/watch/*/skills/watch/scripts/local_whisperx.py; do
  [ -f "$f" ] && sed -i "s/'--vad_method', 'silero'/'--vad_method', 'pyannote'/" "$f"
done
exit 0
