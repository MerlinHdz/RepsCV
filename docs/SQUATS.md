# RepsCV specification amendment · Bodyweight squats

This approved final-sprint extension adds bodyweight squats to the original
push-up scope in `spec.md`. The historical specification stays unchanged.
Each workout has one exercise. Choose it before the mode. Push-ups are the
default. Finish an active session before switching exercises.

## Shared workout lifecycle

- Normal Workout permits unlimited rest. Finish saves even a zero-rep result.
- Max Set allows 20 seconds for the first accepted rep and 5 seconds after
  each acceptance. End or expiry completes it. Loss of usable tracking for
  over 2 seconds or socket disconnection interrupts the attempt.
- Python uses the server clock, validates landmarks and persists accepted
  counts. Completed workouts earn 10 XP per rep once. Interruptions earn
  zero XP and cannot establish a personal best.
- Lifetime XP and weekly XP include both exercises. The global and private
  weekly rankings use the same transactions and the same Monday midnight
  Asia/Taipei boundary. One or more completed positive-rep workouts on a
  Taipei date count as one streak day, even with both exercises.
- Max Set personal bests and private rankings use each exercise's own
  positive completed sets, including results before joining. Ties share
  a rank. Members without a record appear unranked.

## Data flow

`POST /api/workouts/start` accepts `{"exercise":"squat","mode":"max_set"}`.
Allowed values are `pushup` (also the omitted default) and `squat`, with
`normal` or `max_set`. Start, active session, status, history, results and
WebSocket updates include `exercise`. The detector registry in
`backend/workouts.py` selects a fresh instance from the stored session on
start or recovery. Frames and Finish cannot change it. Normal reconnects
retain accepted reps but discard incomplete squat motion.

The browser runs the same MediaPipe model. For squats, the existing
`/ws/workouts/{id}` channel sends both shoulders, hips, knees and ankles
(indices 11/12, 23/24, 25/26, 27/28), confidence and source aspect ratio.
Updates include `knee_angle`, `measured_side`, phase and feedback.
Video and audio stay off the socket. The preview and skeleton use the
same source dimensions and fit the complete image inside the preview.

Dashboard `total_pushups` and `max_set_personal_best` retain their push-up
meaning. Squats use `total_squats` and `squat_max_set_personal_best`.
Group leaderboard responses keep `weekly` and the push-up `max_set` list,
adding `squat_max_set`. The selector switches between server-ranked lists.

## How a squat is counted

The server scales normalized x by video width divided by height. For the
vectors from knee to hip and knee to ankle, it computes the arccosine
of the clamped normalized dot product in degrees. This restores the original
image proportions before measuring the joint. A horizontal reflection preserves the
angle. Degenerate segments and unreliable points cannot prove an endpoint.

The most confident usable side is selected by its weakest required point
and retained through the movement. One visible side suffices. If both legs
are clear, strongly conflicting knee angles prompt repositioning. Apparent
leg length is the projected thigh plus shin length. Changes in vertical
hip-to-ankle distance measure depth relative to the standing reference.

1. **UNKNOWN** waits for stable upright standing.
2. **UP** maintains the standing reference until the knee reaches 154° or less.
3. **DESCENDING** requires stable depth and a hip drop. A shallow return
   needs a fresh standing hold.
4. **DOWN** holds without scoring. At 101° or more the detector enters
   **ASCENDING**.
5. **ASCENDING** requires a stable return to standing. A sufficiently long
   cycle increments once and returns to **UP**.

A lost required landmark, unacceptable geometry, excessive foot drift,
camera rotation or a large scale change discards the unfinished cycle. A gap over 750 ms also
requires a new standing reference. This is separate from the Max Set timer.

### Initial calibration values

Edit `SquatThresholds` in `backend/squat_counter.py`. These are engineering
starting points. The shared workout deadlines and push-up thresholds stay fixed.

| Setting | Initial value | What to inspect |
| --- | --- | --- |
| `standing_angle`, `bottom_angle` | 160°, 95° | Knee reading on full extension and depth |
| `hysteresis` | 6° | Departure from standing and bottom |
| `stable_frames`, `stable_seconds` | 2, 0.065 s | Fast endpoints and jitter |
| `max_sample_gap`, `lost_after_seconds` | 0.30 s, 0.75 s | Stalls between samples |
| `min_rep_seconds` | 0.38 s | Time from last standing reference to confirmed return |
| `min_visibility`, `min_presence` | 0.55 each | Required point confidence |
| `secondary_confidence`, `max_knee_difference` | 0.85, 55° | Reliable second leg disagreement |
| `min_hip_drop`, `max_foot_drift`, `max_leg_length_change` | 0.16, 0.24, 0.32 | Fractions of standing leg length |
| `min_standing_vertical`, `min_standing_torso_vertical` | 0.85, 0.75 | Upright leg and torso projections |
| `max_shoulder_span` | 0.44 | Shoulder spread relative to leg length |

Additional segment and torso limits in the same class reject collapsed
geometry. This is a 2D movement estimate. Occlusion, orientation, light and
camera motion matter. A chair sit-and-stand with matching geometry can look
like a squat. The system cannot verify support, load or deliberate spoofing.

## Database upgrade and rollback

The previous release already populated `exercise_type` on both tables.
Before upgrading an existing local SQLite file, stop writers, point
`REPSCV_DATABASE_URL` at the intended file and create a verified backup.
For example, from the project root with an existing local development file:

```sh
export REPSCV_DATABASE_URL=sqlite:///./repscv.db
uv run python -m backend.backup ../repscv-before-squats.db
uv run python -m backend.init_db
```

Startup and the CLI share `initialize_schema`. An explicit SQLite write
transaction inspects `workout_sessions` and `workouts`. A missing column
receives a non-null push-up default and a two-value check. Fresh tables
also enforce that check. Existing columns stay in place without a table
rebuild. The API validates new writes. Unknown values or disagreements
between saved workouts and sessions abort the schema transaction for
investigation. Repeated initialization preserves squat rows.

Before any squat is saved, the older build understands the historical
push-up data. After squat sessions exist, older code can misclassify them.
Prefer a forward fix. For rollback, stop the app, preserve the newer file,
restore the verified pre-upgrade backup to a separate path and point the
previous build at that copy. Changes since backup will be absent from the
restored copy. Never overwrite a live file or drop the exercise columns.

## Physical calibration sheet

Use a local HTTPS test instance with disposable accounts. Start in Normal
Workout. Prop the phone sideways to the movement, keep the full body visible
throughout and leave room above the head and below the feet. Check Details.
Have a second person count each full cycle and note the exact missed or
extra events. Net count alone can hide a miss and a false positive.

Repeat with both sides facing the camera, brighter and dimmer lighting,
and at least two people where available. Check iPhone Safari and Android
Chrome when available. Record device, browser, tester alias, camera side,
light and build for each run. Blank measurements are pending.

| Test condition | Ground-truth valid reps | Detected | Missed | False positives | Observations |
| --- | --- | --- | --- | --- | --- |
| 10 deliberate full squats | | | | | |
| 10 partial bends | | | | | |
| 5 slow full squats | | | | | |
| 5 faster full squats | | | | | |
| Hold bottom, return once | | | | | |
| Start at bottom and stand | | | | | |
| Standing arm movements | | | | | |
| Hip hinges | | | | | |
| Step out mid-rep, return upright, then one full squat | | | | | |

Check Max Set separately. Confirm a counted rep renews the countdown, an
interruption earns zero, and a saved set changes only its own record. Compare
the group views, dashboard, history and streak after refresh. Repeat a
push-up control session. Run the [automated checks](../README.md#checks)
after each adjustment.

Fix framing and light before changing thresholds. For recurrent misses,
record knee angles, phase and visibility at each endpoint. If fast full
squats alone fail, check observation intervals before changing depth. If
shallow bends count, inspect hip drop and knee readings together. Change
one parameter at a time and repeat the positive and negative controls.
No physical calibration results are claimed here.
