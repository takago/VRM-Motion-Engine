# Shared pose stream v1 (development)

## Connection and security

- Connect to `/v1/motions/poses/realtime` with the same Bearer key as the REST API. Native clients should use TLS for remote connections. Same-origin VRM Motion Engine WebConsole may use `api_key` in its first WebSocket message; arbitrary browser origins are rejected.
- Send `{"type":"start","version":1,"recognize":false}`. Optional `window` (default 4 s, 0.2–9.8 in 0.05-second increments), `hop` (default 2 s, 0.2–window) and `model` (`mg-motionllm-m2t` or `mg-motionllm-m2dt`). Recognition is opt-in.
- The Engine responds with `{"type":"ready","version":1,"session_id":"...","bones":[...]}`. This ID is an unguessable capability within the authenticated Engine; do not publish it. Use a separate socket per avatar. Maximum 32 sessions per process. A session is deleted when its connection closes. Do not use multiple worker processes without implementing shared state.
- Wait for `pose_ready` (contains session_id, seq, time) before referencing a session. ACKs are periodically refreshed. Five seconds with no input closes the stream. Reconnect creates a new ID.

## Frame

One JSON text message per pose, with all five payload fields plus type:

```
{"type":"pose","seq":1,"time":0.05,"rotations":{"hips":[0,0,0,1],"...":"remaining named bones"},"hipsOffset":[0,0,0],"positions":{"hips":[0,0.9,0],"...":"remaining named bones"}}
```

The ellipses above are illustrative, not valid pose data. Required names/order for the recognition adapter:

`hips, leftUpperLeg, rightUpperLeg, spine, leftLowerLeg, rightLowerLeg, chest, leftFoot, rightFoot, upperChest, leftToes, rightToes, neck, leftShoulder, rightShoulder, head, leftUpperArm, rightUpperArm, leftLowerArm, rightLowerArm, leftHand, rightHand`.

Use named keys, not positional arrays at the public API. Additional standard VRM finger, eye and jaw rotations and positions are optional. The protocol does not yet support arbitrary custom skeleton names. `seq` and `time` must increase strictly; time is sender monotonic seconds, not UTC. Default client sample target 20 Hz (5–60 configurable in FusionVRM). JSON is bounded to 32 KiB per message. Positions are in the normalized avatar world/scene space (+Y up, VRM +Z forward at rest, anatomical left +X), scaled by 0.9 / rest hip height. They include world root displacement. Rotations are rest-relative LOCAL unit quaternions xyzw, not world quaternions. `hipsOffset` is VRMA-reference rest-relative offset scaled to 0.9 m; client generation normally clears horizontal offset so avatar world root translation is not applied twice. Optional missing toe/torso joints are synthesized by the client; their rotations default to identity. Model replacement must start a new session.

The Engine keeps at most 601 frames and about 10 seconds, in memory only. A 1 s gap resets history and latest data older than 1 s cannot condition generation. Recognition resamples complete windows to 20 Hz; gaps above 0.5 s are not recognized. The recognition worker reads the newest complete window; slow inference does not queue obsolete windows or block frame receipt. Output `{"type":"caption","start":...,"end":...,"text":"...","model":"..."}` uses the input sender time base. `recognition_error` is nonfatal. Recognition is not a guarantee of ground-truth motion.

## Integration

REST `POST /v1/motions/generations` and `/v1/motions/captures` accept `session_id` and optional explicit `initialPose`. `POST /v1/motions/voice` accepts `session_id`, `initialPose` (JSON text field), `targetPose` (JSON text field) alongside multipart audio. MCP generation/voice/capture accept the same session selection. Voice live listening emits speech/listening state and completed WAV utterances; the subsequent generation can reference the pose session. Explicit pose overrides latest session pose, so prefetch must use the expected end pose of the preceding clip. If neither is specified, generation uses the backend default starting pose. Stale/unknown session returns 409, not a silent neutral pose. Client fallback to explicit local pose is used when no fresh session is available before sending the request.

`motion_api/pose.py` validates the shared representation and adapts to ARDY's original 20 rotations. `video-to-vrma` exposes the 22 body bones including upperChest and interpolates over the first 0.35 s, retaining model-specific tracking. The recognition backend receives a resampled array of shape [frames,22,3] over its internal `/v1/motions/describe-poses` API. Its HumanML3D adapter uses the existing fixed skeleton dimensions and 263-feature transform. Existing VRMA APIs remain unchanged. A different trained model needs a new adapter and registration; there is no universal model loader or automatic arbitrary skeleton conversion in this development version.

## Deployment

Use the Engine's pinned backend revisions and the [setup/update guide](setup.md). The Docker build bundles WebConsole sources; when running directly, run `make build-ui`. For access through OpenAI-Compat-Gateway, use its existing backend/passthrough key and generic WebSocket forwarding. For behavior controls, see [Behavior v2](behavior-v2.md).
