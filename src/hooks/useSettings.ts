import { useCallback, useState } from 'react'
import { storage, type AppSettings } from '../services/storageService'
import type { NoteMode, NoteStyle } from '../types'

/** 排版偏好（风格 + 详细度），写入 LocalStorage，全局共享同一份默认值 */
export function useSettings() {
  const [settings, setSettings] = useState<AppSettings>(() => storage.getSettings())

  const update = useCallback((patch: Partial<AppSettings>) => {
    setSettings(storage.saveSettings(patch))
  }, [])

  const setStyle = useCallback((style: NoteStyle) => update({ style }), [update])
  const setMode = useCallback((mode: NoteMode) => update({ mode }), [update])

  return { settings, update, setStyle, setMode }
}
