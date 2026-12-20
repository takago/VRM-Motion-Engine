# Behavior v2 (experimental)

The pose stream itself retains version 1. Clients opt in with `behavior_version: 2` in the initial hello. The ready features include `behavior-v2`. Clients without opt-in can send poses and request recognition, but cannot send behavior controls.

- `behavior_state` carries a monotonically increasing `state_seq` for changed state, `revision`, `client_phase`, `loading_id`, `playing_id`, and `last_terminal`. A loading motion is not playing. The terminal record identifies the session, policy revision, motion, outcome and pose boundary.
- `behavior_ack` carries `event_seq`, motion ID, revision, status (`started`, `finished`, `rejected`, `stopped`) and, for renderer events, `pose_seq` and `pose_time`. The server returns `behavior_ack_received` with the event sequence. Clients retry until receipt within the session. Repeated terminal state and ACKs do not complete a motion twice.
- Recognition reports contain capture revision, pose epoch and start/end sample sequence. A result from a superseded revision is not adopted for planning. Normal behavior uses recent valid observations; post-transition verification requires a fully post-completion interval including interpolation support samples. Uncertain-posture waits require a new observation.
- Temporary UI inhibition holds dispatch rather than resetting the avatar. Missing completion does not imply success; v2 reports overdue completion instead of automatically resetting or discarding execution. An actual renderer terminal event or terminal snapshot reconciles it. Disconnect creates a new session.

## WebConsole

The built-in WebConsole opts into `behavior_version: 2`. Behavior-v1 is not supported. The pose protocol remains version 1.

`web/behavior-session.js` owns the Engine clip lifecycle. Async decode results are accepted only for the same active clip, session and revision. Loading never advertises `playing_id`. Actual start and natural finish enqueue their own events; manual interruption emits `stopped`, not `finished`. Duplicate clip IDs are ignored within the recent history for a revision. Switching mode, replacing the avatar, logging out or losing the socket invalidates outstanding work. On transport reconnect, the previously selected behavior mode can resume on a new session; explicit manual actions turn it off.

`web/pose-session.js` sends the latest pose first, then lifecycle events, then state. Each event retains its original sequence and monotonic pose boundary across retries (400 ms until receipt). A terminal snapshot remains in state; identical state heartbeats retain their sequence number. Pose ACKs must match a recently transmitted sample in the current session. Recognition captions from a different behavior revision are ignored. The independent continuous-demo generation scheduler is unchanged.

See [WebConsole controls](studio.md) for usage and [development](development.md) for builds and release validation. The UI bundle is generated from the `web/` sources; do not edit it by hand.
