import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import App from './App'
import { api, type WorkoutResult } from './api'

vi.mock('./api', () => ({ api: {
  me: vi.fn(), register: vi.fn(), login: vi.fn(), logout: vi.fn(),
  history: vi.fn(), profile: vi.fn(), status: vi.fn(), dashboard: vi.fn(), leaderboard: vi.fn(),
  departments: vi.fn(),
  groups: vi.fn(), group: vi.fn(), createGroup: vi.fn(), joinGroup: vi.fn(),
  groupRankings: vi.fn(), leaveGroup: vi.fn(), deleteGroup: vi.fn(),
} }))

vi.mock('./PoseDetector', () => ({ default: ({ mode, exercise, resume, onSessionStarted, onResult }: {
  exercise: 'pushup' | 'squat'; mode: string; resume?: { id: number }; onSessionStarted: (session: { id: number; mode: 'normal' | 'max_set'; rep_count: number; status: string; started_at: string }) => void
  onResult: (result: WorkoutResult) => void
}) => <div>
  <p>Selected: {exercise}</p>
  <p>Camera mode: {mode}</p>
  {resume && <p>Resume workout: {resume.id}</p>}
  <button onClick={() => onSessionStarted({ id: 1, mode: mode as 'normal' | 'max_set', rep_count: 0, status: 'active', started_at: '2026-11-11T00:00:00Z' })}>Mock start</button>
  <button onClick={() => onResult({ type: 'workout_result', exercise, session_id: 1,
    mode: mode as WorkoutResult['mode'], status: 'completed', rep_count: 3,
    duration_ms: 65000, xp_earned: 30, new_personal_best: true,
    completed_at: '2026-11-11T00:00:00Z' })}>Mock finish</button>
  <button onClick={() => onResult({ type: 'workout_result', exercise, session_id: 1,
    mode: mode as WorkoutResult['mode'], status: 'interrupted', rep_count: 3,
    duration_ms: 65000, xp_earned: 0, new_personal_best: false,
    completed_at: null })}>Mock interruption</button>
</div> }))

const user = { id: 1, username: 'student', department: null, csrf_token: 'csrf', active_workout: null }
const result: WorkoutResult = { type: 'workout_result', session_id: 7, mode: 'max_set', status: 'completed',
  rep_count: 3, duration_ms: 65000, xp_earned: 30, new_personal_best: true, completed_at: '2026-11-11T00:00:00Z' }
const activity_days = [5, 6, 7, 8, 9, 10, 11].map(day => ({
  date: `2026-11-${String(day).padStart(2, '0')}`, active: false,
}))
const dashboard = { current_streak_days: 0, active_today: false, activity_days, total_squats: 0, squat_max_set_personal_best: null, username: 'student', lifetime_xp: 30, weekly_xp: 30, total_pushups: 3,
  max_set_personal_best: 3, recent_workouts: [result], week_start: '2026-11-08T16:00:00Z',
  week_end: '2026-11-15T16:00:00Z', timezone: 'Asia/Taipei' as const }
const leaderboard = { period: 'weekly' as const, week_start: dashboard.week_start,
  week_end: dashboard.week_end, timezone: 'Asia/Taipei' as const, current_user_rank: 1,
  entries: [{ rank: 1, user_id: 1, username: 'student', weekly_xp: 30, is_current_user: true },
    { rank: 1, user_id: 2, username: 'peer', weekly_xp: 30, is_current_user: false }] }

beforeEach(() => {
  vi.resetAllMocks()
  window.history.replaceState({}, '', '/')
  sessionStorage.clear()
  vi.mocked(api.me).mockResolvedValue(user)
  vi.mocked(api.dashboard).mockResolvedValue(dashboard)
  vi.mocked(api.history).mockResolvedValue([result])
  vi.mocked(api.leaderboard).mockResolvedValue(leaderboard)
  vi.mocked(api.status).mockResolvedValue(result)
  vi.mocked(api.profile).mockResolvedValue(user)
  vi.mocked(api.departments).mockResolvedValue([{ value: 'CS', label: 'CS — Computer Science' }])
  vi.mocked(api.logout).mockResolvedValue(undefined)
})

afterEach(cleanup)

test('registers, reaches dashboard, and opens the camera from workout mode selection', async () => {
  vi.mocked(api.me).mockRejectedValueOnce(new Error('Login required')).mockResolvedValue(user)
  vi.mocked(api.register).mockResolvedValue(user)
  render(<App />)
  fireEvent.click(await screen.findByText(/Create an account/))
  fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'student' } })
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } })
  fireEvent.click(screen.getByRole('button', { name: /Create account/ }))
  await screen.findByText('Your progress')
  fireEvent.click(screen.getByRole('button', { name: /Start workout/ }))
  fireEvent.click(screen.getByRole('button', { name: /Normal/ }))
  expect(screen.getByText('Camera mode: normal')).toBeTruthy()
  expect(screen.queryByRole('navigation', { name: 'Main navigation' })).toBeNull()
  expect(document.querySelector('.app-shell--workout')).toBeTruthy()
})

test('dashboard, history, leaderboard, and profile show persisted data', async () => {
  render(<App />)
  await screen.findByText('Your progress')
  expect(screen.getByText('Recent sessions')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'History' }))
  await screen.findByText('1 completed session')
  expect(screen.getByText('Max Set')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Leaders' }))
  await screen.findByText('Global leaderboard')
  expect(screen.getAllByText('#1')).toHaveLength(3)
  expect(screen.getByText('peer')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Profile' }))
  expect(screen.getByText('NTHU department not set')).toBeTruthy()
})

test('empty dashboard and history have useful actions', async () => {
  vi.mocked(api.dashboard).mockResolvedValue({ ...dashboard, lifetime_xp: 0, weekly_xp: 0,
    total_pushups: 0, max_set_personal_best: null, recent_workouts: [] })
  vi.mocked(api.history).mockResolvedValue([])
  render(<App />)
  await screen.findByText('No sessions yet')
  expect(screen.getByText('0 days')).toBeTruthy()
  expect(screen.getByText(/to start your streak/)).toBeTruthy()
  expect(screen.getAllByRole('img', { name: /inactive/ })).toHaveLength(7)
  fireEvent.click(screen.getByRole('button', { name: 'History' }))
  await screen.findByText('No workouts recorded')
  fireEvent.click(screen.getByRole('button', { name: 'Start a workout' }))
  expect(screen.getByText(/Pick your/)).toBeTruthy()
})

test('yesterday keeps the server streak visible until today is complete', async () => {
  vi.mocked(api.dashboard).mockResolvedValue({
    ...dashboard, current_streak_days: 9,
    activity_days: activity_days.map(day => ({ ...day, active: day.date !== '2026-11-11' })),
  })
  render(<App />)
  await screen.findByText('9 days')
  expect(screen.getByText(/to keep your streak/)).toBeTruthy()
  expect(screen.getByLabelText('2026-11-11 inactive')).toBeTruthy()
})

test('dashboard error can be retried', async () => {
  vi.mocked(api.dashboard).mockRejectedValueOnce(new Error('offline')).mockResolvedValue(dashboard)
  render(<App />)
  await screen.findByText(/Could not load your dashboard: offline/)
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
  await screen.findByText('Your progress')
})

test('completed result is a dedicated screen with paths back into the app', async () => {
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: /Start workout/ }))
  fireEvent.click(screen.getByRole('button', { name: /Max/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Mock finish' }))
  await screen.findByText('✦ New Max Set personal best')
  expect(screen.getByRole('heading', { name: 'Workout complete' })).toBeTruthy()
  expect(screen.getByText('Valid reps').nextElementSibling?.textContent).toBe('3')
  expect(screen.getByText('1:05')).toBeTruthy()
  expect(screen.getByText('30')).toBeTruthy()
  expect(screen.getByRole('button', { name: /View history/ })).toBeTruthy()
  vi.mocked(api.dashboard).mockResolvedValue({
    ...dashboard, current_streak_days: 1, active_today: true,
    activity_days: activity_days.map(day => ({ ...day, active: day.date === '2026-11-11' })),
  })
  fireEvent.click(screen.getByRole('button', { name: 'Dashboard' }))
  await screen.findByText('1 day')
  expect(screen.getByText('Today’s activity is complete.')).toBeTruthy()
  expect(screen.getByLabelText('2026-11-11 completed')).toBeTruthy()
  await screen.findByText('Your progress')
  expect(screen.getByRole('navigation', { name: 'Main navigation' })).toBeTruthy()
})

test('interrupted result shows zero XP, and refresh loads a saved result', async () => {
  window.history.replaceState({}, '', '/#/result/7')
  render(<App />)
  await screen.findByText('✦ New Max Set personal best')
  cleanup()
  window.history.replaceState({}, '', '/')
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: /Start workout/ }))
  fireEvent.click(screen.getByRole('button', { name: /Max/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Mock interruption' }))
  await screen.findByText(/This attempt earned no XP or personal best/)
  expect(screen.getByRole('heading', { name: 'Set interrupted' })).toBeTruthy()
  expect(screen.queryByText('✦ New Max Set personal best')).toBeNull()
  expect(screen.getByText('0')).toBeTruthy()
})

test('results open the weekly leaderboard and an interrupted attempt cannot show award styling or a PB', async () => {
  // A contradictory award field must never turn an interruption into a celebration.
  vi.mocked(api.status).mockResolvedValue({ ...result, status: 'interrupted', completed_at: null })
  window.history.replaceState({}, '', '/#/result/7')
  render(<App />)
  await screen.findByRole('heading', { name: 'Set interrupted' })
  expect(screen.getByText('XP earned').nextElementSibling?.textContent).toBe('0')
  expect(document.querySelector('.result-xp-earned, .pb-banner')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Leaderboard' }))
  await screen.findByText('Global leaderboard')
  expect(api.leaderboard).toHaveBeenCalled()
})

test.each([
  { ...result, rep_count: 0, xp_earned: 0, new_personal_best: false },
  { ...result, mode: 'normal' as const },
  { ...result, new_personal_best: false },
])('saved $mode result with $rep_count reps only shows the awarded XP', async (saved) => {
  vi.mocked(api.status).mockResolvedValue(saved)
  window.history.replaceState({}, '', '/#/result/7')
  render(<App />)
  await screen.findByRole('heading', { name: 'Workout complete' })
  expect(screen.getByText('XP earned').nextElementSibling?.textContent).toBe(String(saved.xp_earned))
  expect(document.querySelector('.pb-banner')).toBeNull()
  if (!saved.xp_earned) expect(document.querySelector('.result-xp-earned')).toBeNull()
})

test('navigation warns before leaving an active Max Set', async () => {
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: /Start workout/ }))
  fireEvent.click(screen.getByRole('button', { name: /Max/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Mock start' }))
  fireEvent.click(screen.getByRole('button', { name: 'RepsCV dashboard' }))
  expect(confirm).toHaveBeenCalled()
  expect(screen.getByText('Camera mode: max_set')).toBeTruthy()
  confirm.mockRestore()
})

test('refresh resumes an active Normal Workout from the server', async () => {
  vi.mocked(api.me).mockResolvedValue({ ...user, active_workout: {
    id: 9, mode: 'normal', rep_count: 4, status: 'active', started_at: '2026-11-11T00:00:00Z',
  } })
  render(<App />)
  await screen.findByText('Normal Workout in progress')
  fireEvent.click(screen.getByRole('button', { name: 'Resume' }))
  await waitFor(() => expect(screen.getByText('Resume workout: 9')).toBeTruthy())
})

const crew = {
  id: 7, name: 'Morning crew', role: 'owner' as const, member_count: 2, owner_id: 1,
  created_at: dashboard.week_start, invite_code: 'ABCDEF0123456789',
  members: [{ user_id: 2, username: 'peer' }, { user_id: 1, username: 'student' }],
}

function setupGroups(role: 'owner' | 'member' = 'owner') {
  vi.mocked(api.groups).mockResolvedValue([])
  vi.mocked(api.group).mockResolvedValue({ ...crew, role, owner_id: role === 'owner' ? 1 : 2 })
  vi.mocked(api.groupRankings).mockResolvedValue({ weekly: leaderboard, squat_max_set: [
    { rank: 1, user_id: 1, username: 'student', rep_count: 8, is_current_user: true },
    { rank: null, user_id: 2, username: 'peer', rep_count: null, is_current_user: false },
  ], max_set: [
    { rank: 1, user_id: 2, username: 'peer', rep_count: 14, is_current_user: false },
    { rank: null, user_id: 1, username: 'student', rep_count: null, is_current_user: true },
  ] })
}

test('groups can retry, validate a name and wait for one successful creation before navigating', async () => {
  setupGroups()
  vi.mocked(api.groups).mockRejectedValueOnce(new Error('Offline'))
  let finish!: (value: { id: number }) => void
  vi.mocked(api.createGroup).mockReturnValue(new Promise(resolve => { finish = resolve }))
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: 'Groups' }))
  await screen.findByText('Offline')
  fireEvent.click(screen.getByText('Try again'))
  await screen.findByText('No groups yet')
  fireEvent.click(screen.getByText('Create group'))
  const name = screen.getByLabelText('Group name')
  fireEvent.change(name, { target: { value: '   ' } })
  fireEvent.click(screen.getByText('Create'))
  expect(screen.getByText('Enter a group name.')).toBeTruthy()
  expect(api.createGroup).not.toHaveBeenCalled()
  fireEvent.change(name, { target: { value: '  Morning crew  ' } })
  fireEvent.click(screen.getByText('Create'))
  expect(screen.getByText('Saving…').hasAttribute('disabled')).toBe(true)
  fireEvent.submit(name.closest('form')!)
  expect(api.createGroup).toHaveBeenCalledExactlyOnceWith(crew.name, 'csrf')
  expect(api.group).not.toHaveBeenCalled()
  finish({ id: 7 })
  await screen.findByText(crew.invite_code)
  expect(window.location.hash).toBe('#/groups/7')
})

test('join normalizes pasted codes, handles failure and opens the returned membership', async () => {
  setupGroups('member')
  window.history.replaceState({}, '', '/groups')
  vi.mocked(api.joinGroup).mockRejectedValueOnce(new Error('Invalid invitation')).mockResolvedValue({ id: 7 })
  render(<App />)
  fireEvent.click(await screen.findByText('Join group'))
  fireEvent.change(screen.getByLabelText('Invitation code'), { target: { value: ' abcd-ef01 23456789 ' } })
  fireEvent.click(screen.getByText('Join'))
  await screen.findByText('Invalid invitation')
  expect(api.joinGroup).toHaveBeenCalledExactlyOnceWith(crew.invite_code, 'csrf')
  expect(api.group).not.toHaveBeenCalled()
  fireEvent.click(screen.getByText('Join'))
  await screen.findByText('Leave group')
  expect(api.group).toHaveBeenCalledWith(7)
})

test('group card opens tied weekly standings, personal records and members with a copy fallback', async () => {
  setupGroups()
  window.history.replaceState({}, '', '/#/groups')
  vi.mocked(api.groups).mockResolvedValue([crew])
  render(<App />)
  fireEvent.click(await screen.findByText('2 members · Owner'))
  await screen.findByText(crew.invite_code)
  expect(screen.getAllByText('#1')).toHaveLength(2)
  expect(screen.getAllByText('XP')[0].parentElement?.textContent).toBe('30 XP')
  expect(screen.getByText('student').closest('li')?.classList.contains('is-you')).toBe(true)
  fireEvent.click(screen.getByText('Max Set'))
  expect(screen.getByText('reps').parentElement?.textContent).toBe('14 reps')
  expect(screen.getByText('No record').closest('li')?.textContent).toContain('student')
  fireEvent.click(screen.getByText('Members'))
  expect(screen.getByText('Owner').closest('li')?.textContent).toContain('student')
  expect(screen.getByText('Member').closest('li')?.textContent).toContain('peer')
  fireEvent.click(screen.getByText('Copy code'))
  await screen.findByText(/copy it manually/)
})

test.each(['owner', 'member'] as const)('%s can cancel, retry and confirm only their permitted action', async role => {
  setupGroups(role)
  window.history.replaceState({}, '', '/groups/7')
  const owner = role === 'owner'
  const perform = owner ? api.deleteGroup : api.leaveGroup
  vi.mocked(perform).mockRejectedValueOnce(new Error('Please retry')).mockResolvedValue({})
  const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValue(true)
  try {
    render(<App />)
    const button = await screen.findByText(owner ? 'Delete group' : 'Leave group')
    expect(screen.queryByText(owner ? 'Leave group' : 'Delete group')).toBeNull()
    fireEvent.click(button)
    expect(confirm).toHaveBeenCalledWith(expect.stringMatching(owner ? /keeps their workouts and XP/ : /rejoin/))
    expect(perform).not.toHaveBeenCalled()
    fireEvent.click(button)
    await screen.findByText('Please retry')
    expect(api.groups).not.toHaveBeenCalled()
    fireEvent.click(button)
    await screen.findByText('No groups yet')
    expect(perform).toHaveBeenCalledWith(7, 'csrf')
    expect(window.location.hash).toBe('#/groups')
  } finally {
    confirm.mockRestore()
  }
})

test('unavailable group deep link shows no private data and offers a route back', async () => {
  setupGroups()
  vi.mocked(api.groupRankings).mockRejectedValue(new Error('Group unavailable'))
  window.history.replaceState({}, '', '/groups/7')
  render(<App />)
  await screen.findByText('Group unavailable')
  expect(screen.queryByText(crew.invite_code)).toBeNull()
  fireEvent.click(screen.getByText('← All groups'))
  await screen.findByText('No groups yet')
})

test('push-ups are selected by default and squats carry through to the Max Set result', async () => {
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: /Start workout/ }))
  expect(screen.getByText('Push-ups').getAttribute('aria-pressed')).toBe('true')
  fireEvent.click(screen.getByText('Squats'))
  expect(screen.getByText('Squats').getAttribute('aria-pressed')).toBe('true')
  fireEvent.click(screen.getByRole('button', { name: /Max/ }))
  expect(screen.getByText('Selected: squat')).toBeTruthy()
  fireEvent.click(screen.getByText('Mock finish'))
  expect(screen.getByText('Squats · Max Set')).toBeTruthy()
  expect(document.querySelector('.pb-banner')?.textContent).toContain('Squats')
})

test('dashboard totals and history distinguish both exercises and legacy entries', async () => {
  const squat = { ...result, session_id: 8, exercise: 'squat' as const, rep_count: 12 }
  vi.mocked(api.dashboard).mockResolvedValue({ ...dashboard, total_squats: 17, squat_max_set_personal_best: 12 })
  vi.mocked(api.history).mockResolvedValue([squat, result])
  render(<App />)
  const push = await screen.findByText('Total push-ups')
  const leg = screen.getByText('Total squats')
  expect(push.nextElementSibling?.textContent).toBe('3')
  expect(leg.nextElementSibling?.textContent).toBe('17')
  expect(push.parentElement?.textContent).toContain('Max Set PB · 3')
  expect(leg.parentElement?.textContent).toContain('Max Set PB · 12')
  fireEvent.click(screen.getByText('History'))
  await screen.findByRole('button', { name: /View Squats · Max Set/ })
  expect(screen.getByRole('button', { name: /View Push-ups · Max Set/ })).toBeTruthy()
})

test('resuming a squat session uses the saved choice and the missing squat PB is empty', async () => {
  vi.mocked(api.me).mockResolvedValue({ ...user, active_workout: {
    id: 5, mode: 'normal', exercise: 'squat', status: 'active', rep_count: 2, started_at: dashboard.week_start,
  } })
  render(<App />)
  const card = await screen.findByText('Total squats')
  expect(card.parentElement?.textContent).toContain('Max Set PB · —')
  fireEvent.click(screen.getByText('Resume'))
  expect(screen.getByText('Selected: squat')).toBeTruthy()
  expect(screen.queryByRole('group', { name: 'Exercise' })).toBeNull()
})

test('group Max Set switch preserves server order, missing records and combined weekly XP', async () => {
  setupGroups()
  window.history.replaceState({}, '', '/groups/7')
  render(<App />)
  fireEvent.click(await screen.findByText('Max Set'))
  expect(screen.getByText('Push-ups').getAttribute('aria-pressed')).toBe('true')
  expect(screen.getByText('reps').parentElement?.textContent).toBe('14 reps')
  fireEvent.click(screen.getByText('Squats'))
  expect(screen.getByText('reps').parentElement?.textContent).toBe('8 reps')
  expect(screen.getByText('No record').closest('li')?.textContent).toContain('peer')
  fireEvent.click(screen.getByText('Weekly XP'))
  expect(screen.getAllByText('XP')).toHaveLength(2)
  expect(screen.queryByText('Squats')).toBeNull()
})
