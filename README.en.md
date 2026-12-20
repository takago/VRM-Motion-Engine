# VRM-Motion-Engine

[日本語](README.md) · [MotionAI](https://github.com/takago/MotionAI) · [Releases](https://github.com/takago/VRM-Motion-Engine/releases)

**An open-source engine for generating, recognizing and controlling 3D character motion.**

Share the current pose of a VRM avatar, generate motions from text or spoken commands, and capture motion from video. Generate new motions during playback to keep a character moving continuously. The engine serves as a common backend for AI characters such as [FusionVRM](https://github.com/takago/FusionVRM), games and XR applications.

## Features

- Generate VRMA from text and spoken commands.
- Recognize motion from VRMA files or live skeletal data.
- Pose-conditioned generation and continuous playback.
- LLM-driven autonomous planning, prefetch and standing recovery (experimental).
- Real-time motion capture from cameras and network video.
- REST API, SSE, WebSocket, MCP, unified settings and multilingual processing.

## Architecture

```mermaid
flowchart TD
    C["FusionVRM / MotionAI-DotNet / WebConsole"] <-->|"REST / SSE / WebSocket / MCP"| E["VRM-Motion-Engine"]
    E <--> T["text-to-vrma"]
    E <--> R["vrma-to-text"]
    E <--> V["video-to-vrma"]
    E --- A["voice-to-vrma (library)"]
    E <--> L["LLM / ASR APIs"]
    A <--> L
    S["SRT video"] --> V
```

| Backend | Role |
|---|---|
| [text-to-vrma](https://github.com/takago/text-to-vrma) | Text-to-motion generation |
| [vrma-to-text](https://github.com/takago/vrma-to-text) | Motion recognition from VRMA and poses |
| [voice-to-vrma](https://github.com/takago/voice-to-vrma) | Speech recognition and command interpretation (in-process library) |
| [video-to-vrma](https://github.com/takago/video-to-vrma) | Video motion capture |

## Quick start

Requires Linux x86_64, Git, Make, OpenSSL, Python 3, Docker Engine and Docker Compose v2.30+. Generation and capture require an NVIDIA GPU, a compatible driver and [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html). Recognition also supports CPU execution.

```bash
git clone --recurse-submodules https://github.com/takago/VRM-Motion-Engine.git
cd VRM-Motion-Engine
make init
make config
make up
```

Generation uses GPU 0 and recognition uses the CPU by default. The first run builds images and obtains models. `make init` never overwrites an existing `.env`.

| Purpose | Command |
|---|---|
| Bundled animation and API only (no GPU) | `make up-api` |
| Generation and recognition | `make up` |
| Generation, recognition and capture | `make up-all` |
| All three, with GPU recognition | `make up-all GPU=1` |

See the [setup and operations guide](docs/setup.md) for device assignment and individual services.

## Try the WebConsole

Open [http://127.0.0.1:28003/](http://127.0.0.1:28003/). The bundled Milo avatar and sample VRMA play without authentication. For AI features, enter the motion API key from `.env` in the API connection dialog. Keep the key private.

```bash
sed -n 's/^MOTION_API_KEY=//p' .env
```

- Enter `Wave your right hand.` and generate/play a motion.
- Use the automatic continuous mode to prefetch new motions.
- Enable continuous pose recognition to describe the current movement.
- Configure an LLM to try policy-driven behavior and standing recovery.

![WebConsole example (screenshot from before the UI rename)](docs/motion-studio.png)

Voice commands require ASR and LLM configuration; video requires the capture service. Browser microphone and camera access require HTTPS or localhost. See [WebConsole](docs/studio.md), [voice](docs/voice.md) and [capture](CAPTURE.md).

## Updates and operations

```bash
make status
make update
make up
```

`make update` fast-forwards the current branch and fetches pinned submodules. Redeploy with your original start command (for example `make up-all GPU=1`). Read the [upgrade guide](docs/setup.md#既存環境の更新) to preserve the project name, settings and models. Use `make help` to list operations.

## Clients and APIs

As the common server for [MotionAI](https://github.com/takago/MotionAI), the engine supports [FusionVRM](https://github.com/takago/FusionVRM) and [MotionAI-DotNet](https://github.com/takago/MotionAI-DotNet). Autonomous behavior requires behavior-v2-capable clients (FusionVRM v0.48.0 and MotionAI-DotNet v0.5.0 are the reference client versions). Pose streaming uses Pose Stream v1.

REST and MCP use the same motion Bearer key. `/v1/motions/*` is a project-specific API. See the [API guide](docs/api.md) for examples.

## Documentation

Most operational guides are in Japanese; the pose and behavior specifications are in English.

| Guide | Contents |
|---|---|
| [Setup and operations](docs/setup.md) | Start, update, GPUs, external services and troubleshooting |
| [Unified settings](docs/configuration.md) | Admin UI, LLM/ASR, languages and applying settings |
| [WebConsole](docs/studio.md) | Browser controls, continuous generation and behavior |
| [Voice commands](docs/voice.md) / [Capture](CAPTURE.md) | Input, connections and APIs |
| [REST, SSE, WebSocket and MCP](docs/api.md) | API reference and examples |
| [Pose Stream v1](docs/pose-stream-v1.md) / [Behavior v2](docs/behavior-v2.md) | Pose and behavior protocol specifications |
| [Development](docs/development.md) | Architecture, builds and tests |
| [Changelog](CHANGELOG.md) / [Migration](docs/migration.md) | Releases and upgrading older deployments |

## License and credits

The engine is [MIT-licensed](LICENSE). Backends, model weights and assets have their own terms. Generation uses [ARDY](https://github.com/nv-tlabs/ardy), recognition uses [MG-MotionLLM](https://github.com/BizhuWu/MG-MotionLLM), and capture uses technologies including [InstantHMR](https://github.com/Naturalpad-studio/InstantHMR). The default capture model is `medium-commercial`. See the respective backends and the [WebConsole NOTICE](motion_api/ui/NOTICE.txt).
