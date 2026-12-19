import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import ExercisePicker from '../components/ExercisePicker'
import { api, type Exercise, type GroupDetail, type GroupRankings, type User } from '../api'
import { taiwanWeekLabel } from '../format'
import { useResource } from '../useResource'
import { LeaderRow } from './Leaderboard'

function memberCount(count: number) {
  return `${count} ${count === 1 ? 'member' : 'members'}`
}

function LoadError({ message, retry }: { message: string; retry: () => void }) {
  return <div className="error-card" role="alert">
    <p>{message}</p><button type="button" onClick={retry}>Try again</button>
  </div>
}

// A delayed response must not redirect someone who has since left this screen.
function useGroupAction() {
  const pending = useRef(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => () => { pending.current = false }, [])

  async function run<T>(submit: () => Promise<T>, onSuccess: (value: T) => void) {
    if (pending.current) return
    pending.current = true
    setBusy(true)
    setError('')
    try {
      const result = await submit()
      if (pending.current) onSuccess(result)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Please try again.')
    } finally {
      pending.current = false
      setBusy(false)
    }
  }
  return { run, busy, error }
}

type OverviewProps = { csrf: string; onOpen: (id: number) => void }
type Action = 'create' | 'join'

function GroupForm({ action, csrf, onOpen, onCancel }: OverviewProps & { action: Action; onCancel: () => void }) {
  const creating = action === 'create'
  const { run, busy, error } = useGroupAction()
  const [validation, setValidation] = useState('')

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const input = String(new FormData(event.currentTarget).get('value')).trim()
    const code = input.replace(/[\s-]/g, '').toUpperCase()
    if (creating && !input) return setValidation('Enter a group name.')
    if (!creating && !/^[A-F0-9]{16}$/.test(code)) return setValidation('Enter the 16-character invitation code.')
    setValidation('')
    void run(() => creating ? api.createGroup(input, csrf) : api.joinGroup(code, csrf), group => onOpen(group.id))
  }

  return <form className="form-card" onSubmit={submit}>
    <h2>{creating ? 'Create group' : 'Join group'}</h2>
    <label htmlFor="group-input">{creating ? 'Group name' : 'Invitation code'}</label>
    <input id="group-input" name="value" autoFocus required maxLength={creating ? 60 : 128}
      autoComplete="off" autoCapitalize={creating ? 'words' : 'characters'} spellCheck={false}
      placeholder={creating ? 'Morning crew' : 'Paste your code'} disabled={busy}
      onChange={() => setValidation('')} />
    {(validation || error) && <p role="alert">{validation || error}</p>}
    <div className="form-actions">
      <button type="submit" disabled={busy}>{busy ? 'Saving…' : creating ? 'Create' : 'Join'}</button>
      <button type="button" className="button-ghost" disabled={busy} onClick={onCancel}>Cancel</button>
    </div>
  </form>
}

export function Groups({ csrf, onOpen }: OverviewProps) {
  const { data, error, retry, loading } = useResource(api.groups)
  const [action, setAction] = useState<Action | null>(null)
  return <main className="screen groups-screen">
    <div className="screen-heading">
      <p className="eyebrow">Invite only</p>
      <h1>Your <em>groups.</em></h1>
    </div>
    {action
      ? <GroupForm action={action} csrf={csrf} onOpen={onOpen} onCancel={() => setAction(null)} />
      : <div className="form-actions group-actions">
        <button type="button" onClick={() => setAction('create')}>Create group</button>
        <button type="button" className="button-outline" onClick={() => setAction('join')}>Join group</button>
      </div>}
    {loading && <div role="status" className="loading-card">Loading groups…</div>}
    {error && <LoadError message={error} retry={retry} />}
    {data?.length === 0 && !action && <div className="empty-card">
      <strong>No groups yet</strong>
      <p>Create a group or enter a friend’s code to compare weekly XP and Max Set records.</p>
    </div>}
    <div className="workout-list">
      {data?.map(group => <button type="button" key={group.id} className="workout-item group-card"
        onClick={() => onOpen(group.id)}>
        <span className="workout-item-icon" aria-hidden="true">{Array.from(group.name)[0]}</span>
        <span className="workout-item-main"><strong>{group.name}</strong>
          <small>{memberCount(group.member_count)} · {group.role === 'owner' ? 'Owner' : 'Member'}</small>
        </span>
        <span aria-hidden="true">→</span>
      </button>)}
    </div>
  </main>
}

function Invitation({ code }: { code: string }) {
  const [feedback, setFeedback] = useState('')
  async function copy() {
    try {
      await navigator.clipboard.writeText(code)
      setFeedback('Invitation code copied.')
    } catch {
      setFeedback('Select the code above and copy it manually.')
    }
  }
  return <div className="week-banner group-invite">
    <span>Invitation code</span>
    <div><code>{code}</code><button type="button" onClick={copy}>Copy code</button></div>
    <small role="status">{feedback || 'Anyone with this code can join.'}</small>
  </div>
}

const tabs = ['Weekly XP', 'Max Set', 'Members'] as const

function Standings({ group, rankings, userId }: { group: GroupDetail; rankings: GroupRankings; userId: number }) {
  const [tab, setTab] = useState<typeof tabs[number]>('Weekly XP')
  const [exercise, setExercise] = useState<Exercise>('pushup')
  const { weekly } = rankings
  const records = exercise === 'squat' ? rankings.squat_max_set : rankings.max_set
  const weeklyTab = tab === 'Weekly XP'
  return <>
    <div role="group" aria-label="Group views" className="group-tabs">
      {tabs.map(name => <button type="button" key={name} aria-pressed={tab === name}
        onClick={() => setTab(name)}>{name}</button>)}
    </div>
    {tab === 'Members'
      ? <ul className="leader-list" aria-label="Members">
        {group.members.map(member => <li key={member.user_id}
          className={`leader-row ${member.user_id === userId ? 'is-you' : ''}`}>
          <span className="leader-name"><strong>{member.username}</strong>{member.user_id === userId && <small>You</small>}</span>
          <small>{member.user_id === group.owner_id ? 'Owner' : 'Member'}</small>
        </li>)}
      </ul>
      : <>
        {!weeklyTab && <ExercisePicker value={exercise} onChange={setExercise} />}
        <p className="group-caption">{weeklyTab
          ? `${taiwanWeekLabel(weekly.week_start, weekly.week_end)} · Taipei time`
          : records.some(row => row.rep_count !== null) ? 'Best completed Max Set · All time' : 'No Max Set records yet.'}</p>
        <ol className="leader-list" aria-label={tab}>
          {(weeklyTab ? weekly.entries : records).map(entry => <LeaderRow key={entry.user_id} entry={entry} />)}
        </ol>
      </>}
  </>
}

export function GroupDetailScreen({ id, user, onBack }: { id: number; user: User; onBack: () => void }) {
  const load = useCallback(() => Promise.all([api.group(id), api.groupRankings(id)]), [id])
  const { data, loading, error, retry } = useResource(load)
  const action = useGroupAction()
  const group = data?.[0]
  const owner = group?.role === 'owner'

  function exitGroup() {
    if (!group || action.busy) return
    const prompt = owner
      ? `Delete “${group.name}” for everyone? This cannot be undone. Everyone keeps their workouts and XP.`
      : `Leave “${group.name}”? You’ll need an invitation code to rejoin.`
    if (window.confirm(prompt)) {
      void action.run(() => owner ? api.deleteGroup(id, user.csrf_token) : api.leaveGroup(id, user.csrf_token), onBack)
    }
  }

  return <main className="screen groups-screen">
    <button type="button" className="text-action" onClick={onBack}>← All groups</button>
    {loading && <div role="status" className="loading-card">Loading group…</div>}
    {error && <LoadError message={error} retry={retry} />}
    {data && group && <>
      <div className="screen-heading">
        <h1>{group.name}</h1>
        <p>{memberCount(group.member_count)} · {owner ? 'You own this group' : 'You’re a member'}</p>
      </div>
      <Invitation code={group.invite_code} />
      <Standings group={group} rankings={data[1]} userId={user.id} />
      <button type="button" className="text-action group-exit" disabled={action.busy} onClick={exitGroup}>
        {action.busy ? 'Please wait…' : owner ? 'Delete group' : 'Leave group'}
      </button>
      {action.error && <p className="error-message" role="alert">{action.error}</p>}
    </>}
  </main>
}
