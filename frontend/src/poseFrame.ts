import type { Exercise } from './api'

type Landmark = { x: number; y: number; visibility: number; presence?: number }

const PUSHUP_POINTS: Record<number, string> = {
  11: 'left_shoulder', 13: 'left_elbow', 15: 'left_wrist',
  23: 'left_hip', 27: 'left_ankle',
  12: 'right_shoulder', 14: 'right_elbow', 16: 'right_wrist',
  24: 'right_hip', 28: 'right_ankle',
}

const SQUAT_POINTS: Record<number, string> = {
  11: 'left_shoulder', 23: 'left_hip', 25: 'left_knee', 27: 'left_ankle',
  12: 'right_shoulder', 24: 'right_hip', 26: 'right_knee', 28: 'right_ankle',
}

// Preview guidance only. Python assesses form and counts after the workout starts.
export function previewFraming(landmarks: Landmark[] | undefined, exercise: Exercise = 'pushup') {
  if (!landmarks?.length) return 'empty'
  function inFrame(index: number) {
    const point = landmarks?.[index]
    return point && point.visibility >= 0.5 && (point.presence ?? point.visibility) >= 0.5
      && point.x >= 0 && point.x <= 1 && point.y >= 0 && point.y <= 1
  }
  const sides = exercise === 'squat' ? [[11, 23, 25, 27], [12, 24, 26, 28]]
    : [[11, 13, 15, 23, 27], [12, 14, 16, 24, 28]]
  const sideInView = sides.some((side) => side.every(inFrame))
  return sideInView ? 'framed' : 'partial'
}

export function poseFrame(landmarks: Landmark[] | undefined, aspectRatio: number, exercise: Exercise = 'pushup') {
  if (!landmarks) return { aspect_ratio: aspectRatio, landmarks: null }
  const points: Record<string, Landmark & { presence: number }> = {}
  for (const [index, name] of Object.entries(exercise === 'squat' ? SQUAT_POINTS : PUSHUP_POINTS)) {
    const point = landmarks[Number(index)]
    if (point) {
      points[name] = {
        x: point.x, y: point.y,
        visibility: point.visibility,
        presence: point.presence ?? point.visibility,
      }
    }
  }
  return { aspect_ratio: aspectRatio, landmarks: points }
}
