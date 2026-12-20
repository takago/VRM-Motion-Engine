# Behavior v2 (experimental)

The pose stream itself retains version 1. Clients opt in with `behavior_version: 2` in the initial hello. The ready features include `behavior-v2`. Clients without opt-in retain behavior-v1 semantics.

- `behavior_state` carries a monotonically increasing `state_seq` for changed state, `revision`, `client_phase`, `loading_id`, `playing_id`, and `last_terminal`. A loading motion is not playing. The terminal record identifies the session, policy revision, motion, outcome and pose boundary.
- `behavior_ack` carries `event_seq`, motion ID, revision, status (`started`, `finished`, `rejected`, `stopped`) and, for renderer events, `pose_seq` and `pose_time`. The server returns `behavior_ack_received` with the event sequence. Clients retry until receipt within the session. Repeated terminal state and ACKs do not complete a motion twice.
- Recognition reports contain capture revision, pose epoch and start/end sample sequence. A result from a superseded revision is not adopted for planning. Normal behavior uses recent valid observations; post-transition verification requires a fully post-completion interval including interpolation support samples. Uncertain-posture waits require a new observation.
- Temporary UI inhibition holds dispatch rather than resetting the avatar. Missing completion does not imply success; v2 reports overdue completion instead of automatically resetting or discarding execution. An actual renderer terminal event or terminal snapshot reconciles it. Disconnect creates a new session.

Validation: 108 selected Python tests passed, 1 skipped, including v2 lifecycle tests and v1 compatibility. Full test collection requires additional dependencies/submodules; actual model inference and end-to-end GUI operation were not tested.
