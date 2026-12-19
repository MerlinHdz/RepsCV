import type { Exercise } from '../api'
import { exerciseLabel } from '../format'

type Props = { value: Exercise; onChange: (value: Exercise) => void }

export default function ExercisePicker({ value, onChange }: Props) {
  return <div className="exercise-picker" role="group" aria-label="Exercise">
    {(['pushup', 'squat'] as const).map(exercise => (
      <button type="button" key={exercise} aria-pressed={exercise === value} onClick={() => onChange(exercise)}>
        <svg width="26" height="26" viewBox="0 0 28 28" fill="none" stroke="currentColor"
          strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          {exercise === 'pushup'
            ? <><circle cx="5" cy="8" r="2.3" /><path d="M25 20 9 11 6 20H3M9 11l5 3" /></>
            : <><circle cx="14" cy="4" r="2.3" /><path d="m13 9-5 7h11l-2 8h4M13 9h11" /></>}
        </svg>
        {exerciseLabel(exercise)}
      </button>
    ))}
  </div>
}
