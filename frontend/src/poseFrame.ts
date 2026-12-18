type Landmark = { x: number; y: number; visibility: number; presence?: number }

const LANDMARK_NAMES: Record<number, string> = {
  11: 'left_shoulder', 13: 'left_elbow', 15: 'left_wrist',
  23: 'left_hip', 27: 'left_ankle',
  12: 'right_shoulder', 14: 'right_elbow', 16: 'right_wrist',
  24: 'right_hip', 28: 'right_ankle',
}

// Preview guidance only. Python assesses form and counts after the workout starts.
export function previewFraming(landmarks: Landmark[] | undefined) {
  if (!landmarks?.length) return 'empty'
  function inFrame(index: number) {
    const point = landmarks?.[index]
    return point && point.visibility >= 0.5 && (point.presence ?? point.visibility) >= 0.5
      && point.x >= 0 && point.x <= 1 && point.y >= 0 && point.y <= 1
  }
  const sideInView = [[11, 13, 15, 23, 27], [12, 14, 16, 24, 28]].some((side) => side.every(inFrame))
  return sideInView ? 'framed' : 'partial'
}

export function poseFrame(landmarks: Landmark[] | undefined, aspectRatio: number) {
  if (!landmarks) return { aspect_ratio: aspectRatio, landmarks: null }
  const points: Record<string, Landmark & { presence: number }> = {}
  for (const [index, name] of Object.entries(LANDMARK_NAMES)) {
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
