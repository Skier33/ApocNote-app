import { afterEach, describe, expect, it, vi } from 'vitest'

import type { ClassNote } from '../types'
import { exportNoteAsPdf } from './exportService'

const NOTE = { courseName: '高等数学', title: '导数与微分' } as ClassNote

function stubBrowser() {
  let afterPrint: (() => void) | undefined
  const print = vi.fn()
  const documentStub = { title: 'ApocNote' }
  const windowStub = {
    print,
    addEventListener: vi.fn((event: string, listener: () => void) => {
      if (event === 'afterprint') afterPrint = listener
    }),
    removeEventListener: vi.fn(),
  }
  vi.stubGlobal('document', documentStub)
  vi.stubGlobal('window', windowStub)
  return { documentStub, windowStub, print, fireAfterPrint: () => afterPrint?.() }
}

describe('exportNoteAsPdf', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  it('使用笔记标题调用打印，并在 afterprint 后恢复原标题', () => {
    const browser = stubBrowser()
    exportNoteAsPdf(NOTE)

    expect(browser.documentStub.title).toBe('ApocNote_高等数学_导数与微分')
    expect(browser.print).toHaveBeenCalledTimes(1)
    expect(browser.windowStub.addEventListener).toHaveBeenCalledWith(
      'afterprint',
      expect.any(Function),
    )

    browser.fireAfterPrint()
    expect(browser.documentStub.title).toBe('ApocNote')
    expect(browser.windowStub.removeEventListener).toHaveBeenCalledWith(
      'afterprint',
      expect.any(Function),
    )
  })

  it('print 立即返回时，下一帧兜底恢复标题', () => {
    vi.useFakeTimers()
    const browser = stubBrowser()
    exportNoteAsPdf(NOTE)
    expect(browser.documentStub.title).toContain('ApocNote_')

    vi.advanceTimersByTime(1200)
    expect(browser.documentStub.title).toBe('ApocNote')
  })
})
