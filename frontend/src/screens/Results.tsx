import type { WorkoutResult } from '../api'
import { exerciseLabel, workoutDate, workoutTitle } from '../format'
import { formatDuration } from '../sessionUi'

type Props = {
  result: WorkoutResult | null
  loading: boolean
  error: string | null
  onRetry: () => void
  onDashboard: () => void
  onLeaderboard: () => void
  onHistory: () => void
  onNewWorkout: () => void
}

export default function Results({ result, loading, error, onRetry, onDashboard, onLeaderboard, onHistory, onNewWorkout }: Props) {
  if (loading) return <div className="screen"><div className="loading-card" role="status">Loading your result…</div></div>
  if (error) return <div className="screen"><div className="error-card" role="alert"><p>Could not load your result: {error}</p><button type="button" onClick={onRetry}>Try again</button></div></div>
  if (!result) return null
  const completed = result.status === 'completed'
  const personalBest = completed && result.mode === 'max_set' && result.rep_count > 0 && result.new_personal_best
  const xp = completed ? result.xp_earned : 0
  return (
    <div className="screen results-screen" data-outcome={result.status}>
      <header className="result-hero">
        <p className="eyebrow">{exerciseLabel(result.exercise)} · {workoutTitle(result)}</p>
        <h1>{completed ? 'Workout complete' : 'Set interrupted'}</h1>
        {!completed && <p>This attempt earned no XP or personal best.</p>}
        {result.completed_at && <time dateTime={result.completed_at}>{workoutDate(result.completed_at)}</time>}
      </header>
      <dl className="result-score">
        <div className="result-total"><dt>Valid reps</dt><dd>{result.rep_count}</dd></div>
        <div className={xp > 0 ? 'result-xp-earned' : undefined}><dt>XP earned</dt><dd>{xp}</dd></div>
        <div><dt>Duration</dt><dd>{formatDuration(result.duration_ms)}</dd></div>
      </dl>
      {personalBest && <div className="pb-banner"><span>✦ New Max Set personal best</span> · {exerciseLabel(result.exercise)}</div>}
      <nav className="result-actions" aria-label="Workout result actions">
        <button type="button" onClick={onDashboard}>Dashboard</button>
        <button type="button" className="button-outline" onClick={onLeaderboard}>Leaderboard</button>
        <button type="button" className="button-ghost" onClick={onHistory}>View history</button>
        <button type="button" className="button-ghost" onClick={onNewWorkout}>New workout</button>
      </nav>
    </div>
  )
}
