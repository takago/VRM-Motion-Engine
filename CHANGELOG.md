# Changelog

Release history: [GitHub Releases](https://github.com/takago/VRM-Motion-Engine/releases). This is a summary of published milestones, not an exhaustive commit log.

## Unreleased

## [v0.17.0](https://github.com/takago/VRM-Motion-Engine/releases/tag/v0.17.0)

- Reduce redundant pose validation, resampling, pose conversion and state comparisons.
- Consolidate behavior eligibility and recognition checks, HTTP transport and configuration validation without changing the public protocols.
- Reduce WebConsole pose sampling allocations and redundant session resets; remove unused recording code.
- Remove obsolete source-ZIP submodule registration; use normal Git submodule updates.
- Create the default recognition model directory before startup (main commit [8db6617](https://github.com/takago/VRM-Motion-Engine/commit/8db661777ed78499274b4e28d915fd073641609b)).
- Validate a single resolved Compose configuration in `make config`; add `make help`.
- Reorganize both READMEs, operational guides and migration notes; retain regression coverage.

No intended changes to REST/SSE/WebSocket/MCP wire contracts or backend pins. See [development and release checks](docs/development.md) for required validation before release.

## [v0.16.0](https://github.com/takago/VRM-Motion-Engine/releases/tag/v0.16.0)

- Remove behavior-v1 and legacy prefetch compatibility; require behavior-v2 for autonomous and recovery control.
- Preserve Pose Stream v1, recognition, pose-conditioned generation and WebConsole.
- Set the default Compose project name to `vrm-motion-engine`.
- Reference client versions: FusionVRM v0.48.0, MotionAI-DotNet v0.5.0. See [migration](docs/migration.md) before updating older deployments.

## [v0.15.1](https://github.com/takago/VRM-Motion-Engine/releases/tag/v0.15.1)

- Migrate WebConsole to behavior-v2 with reliable lifecycle events and revision synchronization.

## [v0.15.0](https://github.com/takago/VRM-Motion-Engine/releases/tag/v0.15.0)

- See the [published comparison](https://github.com/takago/VRM-Motion-Engine/compare/v0.14.7...v0.15.0) for changes; no detailed release summary was published.

## [v0.14.7](https://github.com/takago/VRM-Motion-Engine/releases/tag/v0.14.7)

- Rename the bundled browser interface to VRM Motion Engine WebConsole; retain existing URLs and APIs.

## [v0.12.0](https://github.com/takago/VRM-Motion-Engine/releases/tag/v0.12.0) (including v0.11.0)

- Shared 22-bone pose sessions, continuous recognition without intermediate VRMA and pose-conditioned generation.
- Unified persistent LLM/ASR, language and backend settings with separate administrator authentication.
- Centralized motion prompt and recognition translation; host-side `make apply-settings`.

## [v0.10.2](https://github.com/takago/VRM-Motion-Engine/releases/tag/v0.10.2)

- Native Bearer authentication for camera and continuous voice WebSockets; retain same-origin browser authentication.

## [v0.10.1](https://github.com/takago/VRM-Motion-Engine/releases/tag/v0.10.1)

- Continuous voice commands with server-side Silero VAD and a bounded utterance queue.

## [v0.10.0](https://github.com/takago/VRM-Motion-Engine/releases/tag/v0.10.0)

- Rename VRM-Motion-API to VRM-Motion-Engine; refactor engine and backends.
- Introduce `VIDEO_ENABLED` and build the browser bundle from pinned npm dependencies in Docker.

## [v0.9.0](https://github.com/takago/VRM-Motion-Engine/releases/tag/v0.9.0)

- Integrate real-time motion capture from browser cameras and network streams; add capture REST/SSE/WebSocket/MCP interfaces.

## [v0.8.3](https://github.com/takago/VRM-Motion-Engine/releases/tag/v0.8.3)

- Integrate voice-to-vrma for spoken commands; centralize ASR/LLM settings in `.env` and use the host CA bundle.
- Earlier development records: [archived integration notes](docs/history/integration-notes-v0.8.md).
