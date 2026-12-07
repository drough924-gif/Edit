# Claude Video & Animation Master List

This is a cleaned-up, deduplicated version of the "Claude Video & Animation Master List". The original list had most of its links cut down to `https://github.com`, and several tools were listed two or three times.

- **Every GitHub link below was checked on 2026-12-07**, and each one resolved.
- **Install commands come from each project's own README**, not from the original list. Where the two differed, the README wins (see [What changed](#what-changed-from-the-original-list)).
- Commands starting with `/plugin` are typed **inside Claude Code**. Everything else runs in a terminal.
- Plugins and skills run third-party code on your machine, so read a repo before you install it.

## 📱 Using it from your phone

Open a **Claude Code cloud session** on this repo in your **Ultra** environment, then just talk to Claude. Its saved setup script reinstalls the whole editing toolkit whenever a fresh cloud container starts.

1. **Give Claude the footage.** Paste a link (YouTube, TikTok, Instagram, X, Vimeo…) or upload a video.
2. **Say what you want.** For example: *"make this a captioned 9:16 reel"*, *"cut the dead air and ums"*, *"find the 5 best clips for Shorts"*, *"add sound effects"*, *"make a Kurzgesagt-style explainer about X"*.
3. **Claude edits in the cloud** and sends the finished MP4 back to your phone.

Some sites (YouTube especially) sometimes block downloads from cloud servers. If a link fails, upload the file instead.

## ✅ Installed in this repo

| What | Where it lives | Count |
|---|---|---|
| Claude Code plugins | `.claude/settings.json` | 14 |
| Skills | `.claude/skills/` (tracked in `skills-lock.json`) | 318 (plus about 120 more inside the plugins) |
| MCP servers | `.mcp.json`, plus 8 bundled in the plugins | 6 |
| Cloud editing engine | installed by the Ultra environment's setup script ([`scripts/cloud-setup.sh`](scripts/cloud-setup.sh)) | 13 tools |
| Desktop-only apps | `tools/` (git submodules) | 6 |

**Cloud editing engine:** FFmpeg, yt-dlp (downloads from 1,500+ sites), auto-editor (cuts silence), PySceneDetect (finds cuts), Whisper (faster-whisper CLI) and WhisperX (the backend for `/watch`), Demucs (splits a song into vocals and instruments), rembg (removes backgrounds), Earshot (sound effects), Manim with LaTeX, Blender 5.3 (headless 3D), ImageMagick and SoX.

**Plugins:** MCP Video Analyzer, Claude Video Vision, Claude Video (`/watch`), Earshot, HyperFrames, Claude Animation Skills, After Effects, Brief2MP4 (plus its `brief2motion` dependency), Premiere Pro MCP, DaVinci Resolve MCP, Descript, FFmpeg Self-Checking, ComfyUI.

**MCP servers in `.mcp.json`:** `kinocut` (about 80 FFmpeg editing operations: trim, merge, captions, effects, audio, shorts and QC), `claudetube`, `fcpxml` (Final Cut Pro), `remocn`, `scenario`, `invideo`.

**Skills from the original list:** Remotion (14), Claude Remotion Skill, Remocn (5), HyperFrames Community (8), Manim (3), Lottie, Reanimate, Blender (3), Three.js (13), Resolve skills by ChaiWithJai (11), Resolve first-pass editor by appariciojunior (12), Talking-Head Auto-Editor, Video Editing Effects, Scenario Labs (95 video, image and audio skills), Take One, Video Studio, Explainroo.

### Replacements for tools that didn't exist

| Missing tool | Replaced with |
|---|---|
| Melvynx Video Agent Skills | [Lemo OpusCar](https://github.com/lemomo-ai/lemo-opuscar) (99 film styles, 26k★) and [Hypit](https://github.com/hypit-ai/hypit) (clones viral videos, 32k★) |
| Meta Edits MCP (Instagram's reels editor) | [Claude Shorts](https://github.com/AgriciDaniel/claude-shorts) (long video to shorts), [Ghost Editor](https://github.com/kurbaitaev/ghost-editor) (raw phone take to finished reel, 19 styles) and [Viprasol Video Editing Skills](https://github.com/Viprasol-Tech/claude-video-editing-skills) (95 reels, shorts and YouTube styles) |
| Motion Graphics + Raw Footage Hybrid | [Talking-Head Editor](https://github.com/griffinwooldridge/talking-head-editor), [Motion Skill](https://github.com/derek-zhuolin/motion-skill) and [Barty-Bart Motion Graphics](https://github.com/Barty-Bart/motion-graphics) (motion B-roll, object separation, SFX) |
| `antipaster` / `ivdezine` | Already covered by SpliceKit and FCPXML (Final Cut Pro) and the official InVideo MCP |

### Extra tools added to make the editor stronger

[Kinocut](https://github.com/KyaniteLabs/kinocut) (FFmpeg MCP), [OpenMotion](https://github.com/nexu-io/openmotion) (reference video to editable motion graphics, 19k★), [OneTake](https://github.com/feitangyuan/onetake) (one-shot motion films), [Motionmaxxing](https://github.com/Tejashmakwana/motionmaxxing), [Motion Video Kit](https://github.com/echris6/motion-video-kit), [Claude Editing Skills](https://github.com/artemnovitckii/claude-editing-skills) (11 talking-head styles), [Bang Motion](https://github.com/bangtutorial/bang-motion), [ReelMimic](https://github.com/edenfunf/reelmimic) (clones a video's style: anime, paper-cutout, pixel art, whiteboard…), [AI Vlog Editing](https://github.com/znyupup/ai-video-editing-skill), [BaoCut](https://github.com/JimLiu/baocut) (transcribe, translate, dub, cut), [OpenChatCut](https://github.com/0xsline/OpenChatCut) and [FireRed OpenStoryline](https://github.com/FireRedTeam/FireRed-OpenStoryline).

### Things to know

- **Desktop-only tools:** Premiere Pro, DaVinci Resolve, Final Cut Pro (SpliceKit and `fcpxml` live mode) and CapCut need those apps installed on a computer. From your phone they won't connect; the Resolve plugin shows as "failed to connect", which is expected. The full list of skills above works in the cloud.
- **Sign-in needed:** Descript, InVideo, Scenario, OpenMotion and Hypit use their own accounts. Run `/mcp` to sign in.
- **Fixes made here:**
  - ClaudeTube is pinned to `mcp<2` (it broke on the new MCP library).
  - Earshot is installed from its GitHub repo. The PyPI package named `earshot` is a different project.
  - `/watch` uses WhisperX's bundled Pyannote voice detector instead of Silero. Silero needs a github.com page that cloud sessions block.
  - The `comfyui-docker` server was removed. The ComfyUI plugin covers it and can use RunPod's cloud GPUs.
- **Trimmed:**
  - 89 Scenario skills for game engines and 3D apps (Unity, Unreal, Godot, Roblox, Maya, ZBrush, 3ds Max), plus 6 OpenMotion developer skills. None of them edit video, and too many skills make Claude Code drop skill descriptions. To get the Scenario ones back: `npx skills add scenario-labs/skills -s '*' -a claude-code -y --copy`.
  - Screenwriting skills (TV and film dramaturgy) were left out for the same reason.
- **Security scans:** the skills installer flagged some skills (Snyk and Socket). The CRITICAL ones were checked by hand:
  - Video Editing Effects: one line runs an optional local file that isn't shipped.
  - OpenMotion: uploads your media to its own cloud service.
  - Socket's "AI anomaly" warnings: no malicious commands were found in those files.
- **Not added:** a Pexels or Pixabay stock-footage MCP. It needs a free API key, so ask if you want it.

### Using it on your computer

```bash
git clone --recursive https://github.com/drough924-gif/Edit.git
cd Edit
claude
```
Say yes when Claude Code asks you to trust the folder, install the plugins and approve the MCP servers. You need Node 22+, ffmpeg, Python 3.10+ and [uv](https://docs.astral.sh/uv/).

Desktop-only apps in `tools/`:
- **SpliceKit** (macOS): follow its README. It patches a *copy* of Final Cut Pro.
- **Resolve Free MCP**: run `pip install -r requirements.txt`, then `claude mcp add davinci-resolve-free -- python tools/davinci-resolve-mcp-free/src/resolve_mcp_bridge.py`.
- **CapCut/OpenCut MCP**: run `npm install && npm run build`, then its installer.
- **OpenMontage**: run `make setup`, then `claude` in that folder.
- **Agent Video Toolkit**: run `uv sync`, then `claude` in that folder, then `/setup` and `/video`.
- **SAM 2**: run `pip install -e tools/sam2`, then download its checkpoints.

---

**Contents:** [1. Watch & hear](#1-watch-hear--track-claudes-eyes--ears) · [2. 2D & motion graphics](#2-2d-animation-motion-graphics--cloning) · [3. 3D](#3-3d-scenes--rendering) · [4. Pro editing apps](#4-pro-editing-apps) · [5. Auto-editing & effects](#5-local-auto-editing--effects) · [6. AI generation & pipelines](#6-ai-generation--full-pipelines) · [7. Directory](#7-directory) · [Not found](#could-not-verify) · [Tips](#before-you-install)

---

## 1. Watch, hear & track (Claude's eyes & ears)

**[MCP Video Analyzer](https://github.com/guimatheus92/mcp-video-analyzer)** (`/video`): detects scene cuts, extracts frames, runs OCR on screen text and merges everything into one timestamped timeline from a URL or a file.
```
/plugin marketplace add guimatheus92/mcp-video-analyzer
/plugin install video@mcp-video-analyzer
```

**[Claude Video Vision](https://github.com/jordanrendric/claude-video-vision)**: frame perception plus Whisper transcription for local files or YouTube. It adjusts FPS and resolution to fit the question.
```
/plugin marketplace add https://github.com/jordanrendric/claude-video-vision
/plugin install claude-video-vision
```

**[ClaudeTube](https://github.com/thoughtpunch/claudetube)**: an MCP server built on yt-dlp and faster-whisper that watches and inspects moments from YouTube, TikTok, X, Instagram, Reddit, Vimeo and 1,500+ other sites. Needs ffmpeg and deno.
```
pip install "claudetube[mcp]"
claude mcp add --transport stdio claudetube -- claudetube-mcp
```

**[Claude Video](https://github.com/bradautomates/claude-video)** (`/watch`): turns a URL or a local file into timestamped frames and a transcript (captions or Whisper).
```
/plugin marketplace add bradautomates/claude-video
/plugin install watch@claude-video
```

**[Earshot](https://github.com/Leonxlnx/earshot)**: lets Claude "hear" its own audio mix and generates UI, film and transition sound effects.
```
/plugin marketplace add Leonxlnx/earshot
/plugin install earshot@earshot
```

**[SAM 2 (Meta Segment Anything 2)](https://github.com/facebookresearch/sam2)**: object tracking and segmentation (rotoscoping) in video. *This is Meta's model and Python library, not a Claude plugin.* Claude can script it for you.
```
git clone https://github.com/facebookresearch/sam2.git && cd sam2 && pip install -e .
```

---

## 2. 2D animation, motion graphics & cloning

**[Remotion Agent Skills (official)](https://github.com/remotion-dev/skills)**: data-driven motion graphics, UI demos and video templates in React.
```
npx skills add remotion-dev/skills
```

**[Claude Remotion Skill](https://github.com/cmak34/claude-remotion-skill)**: turns a folder of materials (screenshots, recordings, narration, music, SFX) into a rendered MP4. *This is the closest match to the name in the original list.*
```
git clone https://github.com/cmak34/claude-remotion-skill ~/.claude/skills/claude-remotion-skill
```

**[Remocn](https://github.com/Remocn/remocn)** ([remocn.dev](https://remocn.dev)): Remotion UI components.
```
npx skills add Remocn/remocn
claude mcp add --transport http remocn https://remocn.dev/mcp   # optional MCP
```

**[HyperFrames](https://github.com/heygen-com/hyperframes)** (HeyGen): renders GSAP animations, product callouts and kinetic typography from plain HTML/CSS.
```
npx skills add heygen-com/hyperframes        # pick "Core Skills"
# or as a plugin:
/plugin marketplace add heygen-com/hyperframes
/plugin install hyperframes@hyperframes
```

**[HyperFrames Community Skills](https://github.com/heygen-com/hyperframes-community-skills)**: one-off community skills for HyperFrames.
```
npx skills add heygen-com/hyperframes-community-skills --list
npx skills add heygen-com/hyperframes-community-skills --skill <skill-name>
```

**[Claude Animation Skills](https://github.com/artemnovitckii/claude-animation-skills)**: style commands such as `/zach-d-films`, `/map-route`, `/breakdown`, `/graph`, `/low-poly` and `/kurzgesagt`. Renders on your own computer. Needs ffmpeg and Node.
```
/plugin marketplace add artemnovitckii/claude-animation-skills
/plugin install animation-skills@claude-animation-skills
```

**[Manim Skill](https://github.com/adithya-s-k/manim_skill)**: math and tech explainers in the style of 3Blue1Brown (Manim CE and ManimGL).
```
npx skills add adithya-s-k/manim_skill/skills/manimce-best-practices adithya-s-k/manim_skill/skills/manimgl-best-practices
```

**[Lottie](https://github.com/diffusionstudio/lottie)** (Diffusion Studio): text to Lottie animation.
```
npx skills add diffusionstudio/lottie
```

**[Explainroo](https://github.com/vincentsch/explainroo)** ([explainroo.com](https://www.explainroo.com)): makes a finished explainer film with sound from a brief. It was the fastest of the 16 skills that the directory tested (see [Tips](#before-you-install)). Tell Claude:
```
Run `npx --yes explainroo docs` and follow what it prints.
```

**[Claude After Effects Skill](https://github.com/AnmolChandiok/claude-after-effects-skill)**: converts code-made animations into editable After Effects projects with live text, shape layers and keyframes.
```
/plugin marketplace add AnmolChandiok/claude-after-effects-skill
/plugin install ae-editable-project@claude-after-effects-skill
```

**[Reanimate](https://github.com/kunguma-vishnu/reanimate)**: rebuilds a reference motion graphic in code ("clone this animation").
```
npx skills add kunguma-vishnu/reanimate
```

---

## 3. 3D scenes & rendering

**[Claude Blender Skills](https://github.com/mromidev/claude-blender-skills)**: realistic Blender animations, including an FPV drone city flight, a forest car chase and a snowy car film.
```
git clone https://github.com/mromidev/claude-blender-skills.git
mkdir -p ~/.claude/skills && cp -r claude-blender-skills/skills/* ~/.claude/skills/
```

**[Three.js Skills](https://github.com/cloudai-x/threejs-skills)**: current, verified three.js knowledge, so the code Claude writes runs on the release you install.
```
npx skills add cloudai-x/threejs-skills
```

**[Brief2MP4](https://github.com/qualixar/brief2mp4)**: writes the animation in GSAP, Three.js or Blender Python, renders it with FFmpeg and checks its own frames before it finishes. The plugin installs only the skill, so you also need Node 22+ and ffmpeg.
```
/plugin marketplace add qualixar/brief2mp4
/plugin install brief2mp4@brief2mp4
```

---

## 4. Pro editing apps

### Adobe Premiere Pro
**[Premiere Pro MCP](https://github.com/leancoderkavy/premiere-pro-mcp)**
```
/plugin marketplace add leancoderkavy/premiere-pro-mcp
/plugin install premiere-pro@premiere-pro-mcp
```

### Final Cut Pro
**[SpliceKit](https://github.com/elliotttate/SpliceKit)**: a command palette and an MCP server with about 200 tools that drive a *running* copy of Final Cut Pro. ⚠️ It patches and re-signs a copy of FCP (your original install is left alone), so read the README before you install it.
```
git clone https://github.com/elliotttate/SpliceKit.git   # then follow the README
```

**[FCPXML MCP Server](https://github.com/DareDev256/fcp-mcp-server)**: works on exported FCPXML, covering timeline analysis, markers, edit lists and project changes. It also has a macOS-only Live Mode. The old `fcpxml-mcp-server` name points to this repo.
```
claude mcp add fcpxml -e FCP_PROJECTS_DIR=~/Movies -- uvx fcp-mcp-server
```

### DaVinci Resolve
**[DaVinci Resolve MCP (Studio)](https://github.com/samuelgursky/davinci-resolve-mcp)**: timelines, bins, markers, color and render controls.
```
claude plugin marketplace add samuelgursky/davinci-resolve-mcp
claude plugin install davinci-resolve-mcp@davinci-resolve-mcp
# or: npx davinci-resolve-mcp setup
```

**[DaVinci Resolve MCP (Free version)](https://github.com/hiteshK03/davinci-resolve-mcp)**: works on the free edition of Resolve and adds local AI for voice, background removal and transcription.
```
git clone https://github.com/hiteshK03/davinci-resolve-mcp.git
cd davinci-resolve-mcp && pip install -r requirements.txt   # then add it to your MCP config (see README)
```

**Resolve first-pass editor**: two repos match this description:
- [appariciojunior/video-editor-skills](https://github.com/appariciojunior/video-editor-skills): turns Claude Code into a "first-pass video editor" for vlogs and classes in **Resolve Studio**. It handles imports, retake and dead-air cuts, B-roll and scoring.
- [ChaiWithJai/davinci-resolve-claude-skills](https://github.com/ChaiWithJai/davinci-resolve-claude-skills): skills for Resolve 20 covering transcript cuts, pacing, B-roll, captions and YouTube export. Install by copying each skill folder into `~/.claude/skills/`. *CC BY-NC 4.0 license: no commercial use.*

### Descript
**[Descript MCP](https://github.com/descriptinc/descript-mcp)**: edit video and audio by editing text.
```
claude mcp add --transport http descript https://api.descript.com/v2/mcp/claude
# or as a plugin:
/plugin marketplace add descriptinc/descript-mcp
/plugin install descript@descript
```

### InVideo
**[InVideo (official CLI + MCP)](https://github.com/invideoio/cli)**: generations use InVideo credits.
```
claude mcp add --transport http invideo https://mcp.invideo.io/mcp
```

### CapCut & OpenCut
**[MCP Video Editor](https://github.com/AISEO-VirtualabDigital/mcp-video-editor)**: an MCP server for editing in CapCut and OpenCut. Install with `npm install`, build it, then run its installer. See its [Getting Started](https://github.com/AISEO-VirtualabDigital/mcp-video-editor/blob/HEAD/docs/GETTING-STARTED.md) guide.

---

## 5. Local auto-editing & effects

**[FFmpeg Self-Checking Skill](https://github.com/kajisho5/ffmpeg-skill)**: runs local FFmpeg edits, checks every cut visually and builds an HTML preview inside a phone frame.
```
npx ffmpeg-skill
# or as a plugin:
claude plugin marketplace add kajisho5/ffmpeg-skill --sparse .claude-plugin
claude plugin install ffmpeg-skill@ffmpeg-skill
```

**[Talking-Head & Podcast Auto-Editor](https://github.com/social-media-skills/video-editing-skill)**: word-level transcription, cuts dead air, filler words and bad retakes, adds punch-in zooms, normalizes audio to -14 LUFS and writes SRT captions.
```
npx skills add social-media-skills/video-editing-skill -g -a claude-code -y
```

**[Video Editing Effects](https://github.com/lowdevco/Video-editing-effects)** (`/effects`): orbit, spotlight, locked-on, glass widgets and typing comment boxes, triggered by timestamps or spoken words. Keeps the original audio.
```
git clone https://github.com/lowdevco/Video-editing-effects.git ~/.claude/skills/effects
```

**[OpenMontage](https://github.com/calesthio/OpenMontage)** ([openmontage.video](https://openmontage.video)): use the `calesthio` repo. The `OpenMontageInc/OpenMontage` copy is graded **CAUTION** by the directory, and its own README points back to `calesthio`.
```
git clone https://github.com/calesthio/OpenMontage.git
```

**[Agent Video Toolkit](https://github.com/digitalsamba/agent-video-toolkit)**: formerly *Claude Code Video Toolkit*, and the old URL still redirects. Runs a narrate, score, generate, compose and render pipeline.
```
git clone https://github.com/digitalsamba/agent-video-toolkit.git
```

---

## 6. AI generation & full pipelines

**ComfyUI MCP**: there are two separate projects:
- [artokun/comfyui-mcp](https://github.com/artokun/comfyui-mcp): a plugin with 42 skills (Flux, WAN, LTX, Qwen and more).
  ```
  /plugin marketplace add artokun/comfyui-mcp
  /plugin install comfy
  ```
- [shawnrushefsky/comfyui-mcp](https://github.com/shawnrushefsky/comfyui-mcp): runs in Docker against your ComfyUI server.
  ```
  claude mcp add comfyui --transport stdio -- docker run -i --rm --pull always -e COMFYUI_URL=http://host.docker.internal:8000 ghcr.io/shawnrushefsky/comfyui-mcp:latest
  ```

**[Scenario Labs Skills](https://github.com/scenario-labs/skills)**: image and video generation through Veo, Kling, Runway and Luma, with ElevenLabs audio.
```
npx skills add scenario-labs/skills
claude mcp add --transport http scenario https://mcp.scenario.com/mcp   # optional MCP
```

**[Take One](https://github.com/talsiach/take-one)**: a multi-agent "director" that turns a brief into a short film.
```
npx skills add talsiach/take-one -g -a claude-code
```

**[Video Studio All-in-One](https://github.com/playlikeboy/video-studio)**: one install. Clone the repo instead if you want the interactive installer, which checks FFmpeg/FFprobe and asks before adding optional tools.
```
npx skills add playlikeboy/video-studio
```

---

## 7. Directory

**[Awesome Claude Video Skills](https://github.com/zhuyansen/awesome-claude-video-skills)**: 634 repos, each one security-graded. A filterable page refreshed every 8 hours is at [agentskillshub.top/best/claude-video-skills](https://agentskillshub.top/best/claude-video-skills/).

---

## Could not verify

These names from the original list did not lead to any public repo I could confirm. Each one now has a replacement (see [Replacements](#replacements-for-tools-that-didnt-exist)).

| Original entry | What I found |
|---|---|
| **Melvynx Video Agent Skills** | Melvynx publishes general Claude Code skills (apex, commit, create-pr…), but none of them are about video. |
| **Meta Edits MCP (macOS)** | No GitHub repo. Secondary sources say Meta's *Edits* desktop app exposes its own local MCP endpoint. Check Meta's official docs. |
| **Motion Graphics + Raw Footage Hybrid Skill** | No exact match. The closest are [derek-zhuolin/motion-skill](https://github.com/derek-zhuolin/motion-skill) and [griffinwooldridge/talking-head-editor](https://github.com/griffinwooldridge/talking-head-editor). |
| `antipaster`, `ivdezine` (owner names only) | No repos found. For InVideo, use the official [invideoio/cli](https://github.com/invideoio/cli) above. |
| **CapCut & OpenCut MCP** link to creatoros.ca | Listed above under the GitHub repo it most likely refers to. |

## What changed from the original list

- **Descript install was broken.** The command pointed at `https://descript.com`. The real MCP URL is `https://api.descript.com/v2/mcp/claude`.
- **Manim:** the README installs from the skill subfolders (`.../skills/manimce-best-practices`), not from the repo root.
- **FFmpeg skill:** installs with `npx ffmpeg-skill` or the plugin marketplace commands, not through `npx skills`.
- **Renamed repos:** Claude Code Video Toolkit is now `digitalsamba/agent-video-toolkit`, and `DareDev256/fcpxml-mcp-server` is now `fcp-mcp-server`.
- **OpenMontage:** use `calesthio/OpenMontage`. The `OpenMontageInc` copy is flagged CAUTION.
- **SAM 2** is Meta's model, not a Claude plugin.
- Removed the duplicates. Sections 1 to 5 and the "Complete Edition" repeated the same tools.

## Before you install

The [directory](https://github.com/zhuyansen/awesome-claude-video-skills) tested 16 video skills end to end. Its findings:
- 🥇 **Fastest finished film:** [explainroo](https://github.com/vincentsch/explainroo), about 2 minutes from brief to a film with sound.
- 🥉 **Building your own design:** [Remotion's skills](https://github.com/remotion-dev/skills) rendered reliably in about 4.5 minutes.
- **HyperFrames** is the most-starred renderer, but it took 23.5 minutes on a 15-second brief.
- **You may not need a skill for a simple promo.** Claude Code with no skill passed every check in 4.4 minutes. A skill earns its place with a look, a workflow or footage to edit.
