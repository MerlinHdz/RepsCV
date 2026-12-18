import type { DashboardSummary } from '../api'

const weekday = new Intl.DateTimeFormat('en', { weekday: 'short', timeZone: 'UTC' })

export default function ActivityStreak({ summary }: { summary: DashboardSummary }) {
  const { current_streak_days: days, active_today: done, activity_days: activity } = summary
  const message = done ? 'Today’s activity is complete.'
    : days ? 'Finish a workout with a valid rep today to keep your streak.'
    : 'Finish a workout with one valid rep to start your streak.'

  return (
    <section className="streak" aria-label="Activity streak">
      <div className="streak-heading">
        <svg aria-hidden="true" viewBox="0 0 24 24" width="32" height="32" fill="currentColor">
          <path d="M13 1c1 6-6 7-4 12-2-1-3-3-3-5-6 8-1 15 6 15 6 0 10-5 8-11-1-3-3-7-7-11Z" />
          <path fill="var(--surface)" d="M13 12c0 3-4 4-4 7a3 3 0 0 0 6 0c0-3-1-5-2-7Z" />
        </svg>
        <div><h3>Activity streak</h3><strong>{days} {days === 1 ? 'day' : 'days'}</strong></div>
      </div>
      <ol aria-label="Last seven days in Taipei">
        {activity.map(({ date, active }, index) => (
          <li key={date} aria-current={index === activity.length - 1 ? 'date' : undefined}>
            <time dateTime={date}>{weekday.format(new Date(date))}</time>
            <span role="img" aria-label={`${date} ${active ? 'completed' : 'inactive'}`} data-active={active}>
              {active ? '✓' : '·'}
            </span>
          </li>
        ))}
      </ol>
      <p>{message}</p>
    </section>
  )
}
