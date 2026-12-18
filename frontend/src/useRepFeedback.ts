import { useEffect, useRef, useState } from 'react'

const preferenceKey = 'repscv.repCues'

function savedPreference() {
  try { return localStorage.getItem(preferenceKey) === 'on' }
  catch { return false }
}

function playTone(context: AudioContext) {
  const tone = context.createOscillator()
  const volume = context.createGain()
  const now = context.currentTime
  tone.frequency.setValueAtTime(660, now)
  tone.frequency.exponentialRampToValueAtTime(880, now + 0.09)
  volume.gain.setValueAtTime(0, now)
  volume.gain.linearRampToValueAtTime(0.08, now + 0.008)
  volume.gain.exponentialRampToValueAtTime(0.0001, now + 0.12)
  tone.connect(volume)
  volume.connect(context.destination)
  tone.onended = () => { tone.disconnect(); volume.disconnect() }
  tone.start(now)
  tone.stop(now + 0.13)
}

export function useRepFeedback() {
  const [enabled, setEnabled] = useState(savedPreference)
  // Socket handlers outlive the render that installed them.
  const enabledRef = useRef(enabled)
  const audio = useRef<AudioContext | null>(null)
  const numberRef = useRef<HTMLElement>(null)
  const [markedRep, setMarkedRep] = useState<number | null>(null)
  const clearTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)

  function closeAudio() {
    const context = audio.current
    audio.current = null
    if (context) void context.close().catch(() => {})
  }

  useEffect(() => () => {
    clearTimeout(clearTimer.current)
    closeAudio()
  }, [])

  // Call directly from a tap so Safari can unlock audio before the socket reply.
  function unlockAudio() {
    if (!enabledRef.current) return
    try {
      const Audio = window.AudioContext ?? (window as Window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      if (!Audio) return
      const context = audio.current ??= new Audio()
      if (context.state !== 'running') void context.resume().catch(() => {})
    } catch { /* Device audio is optional. */ }
  }

  function setPreference(on: boolean) {
    enabledRef.current = on
    setEnabled(on)
    try { localStorage.setItem(preferenceKey, on ? 'on' : 'off') } catch { /* In-memory preference still works. */ }
    if (on) unlockAudio()
    else closeAudio()
  }

  function clearMark() {
    clearTimeout(clearTimer.current)
    setMarkedRep(null)
  }

  function confirm(rep: number) {
    setMarkedRep(rep)
    clearTimeout(clearTimer.current)
    clearTimer.current = setTimeout(clearMark, 650)
    if (window.matchMedia?.('(prefers-reduced-motion: no-preference)').matches) {
      numberRef.current?.animate?.(
        [{ transform: 'scale(1)' }, { transform: 'scale(1.13)', offset: 0.32 }, { transform: 'scale(1)' }],
        { duration: 260, easing: 'ease-out' },
      )
    }
    if (!enabledRef.current) return
    try { navigator.vibrate?.(20) } catch { /* Some devices disallow vibration. */ }
    try { if (audio.current?.state === 'running') playTone(audio.current) } catch { /* Keep visual feedback. */ }
  }

  return { enabled, setPreference, unlockAudio, numberRef, markedRep, clearMark, confirm }
}
