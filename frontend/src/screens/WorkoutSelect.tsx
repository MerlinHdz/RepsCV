import { useState } from 'react'
import ExercisePicker from '../components/ExercisePicker'
import type { Exercise, Mode } from '../api'

type Props = { onSelect: (choice: { mode: Mode; exercise: Exercise }) => void; onBack: () => void }

export default function WorkoutSelect({ onSelect, onBack }: Props) {
  const [exercise, setExercise] = useState<Exercise>('pushup')
  return (
    <div className="screen workout-select">
      <div className="screen-heading"><p className="eyebrow">Choose your exercise</p><h1>Pick your <em>pace.</em></h1><p>Choose an exercise, then a mode to set up your camera.</p></div>
      <ExercisePicker value={exercise} onChange={setExercise} />
      <div className="mode-options">
        <button type="button" onClick={() => onSelect({ mode: 'normal', exercise })}>
          <span className="mode-number">01 / UNLIMITED REST</span><strong>Normal<br />Workout</strong><span>Move at your pace. Press Finish when you’re done.</span><span className="mode-arrow" aria-hidden="true">↗</span>
        </button>
        <button type="button" onClick={() => onSelect({ mode: 'max_set', exercise })}>
          <span className="mode-number">02 / TIMED SET</span><strong>Max<br />Set</strong><span>First rep in 20 seconds. Keep each next rep within 5.</span><span className="mode-arrow" aria-hidden="true">↗</span>
        </button>
      </div>
      <button type="button" className="text-action" onClick={onBack}>← Back to dashboard</button>
    </div>
  )
}
