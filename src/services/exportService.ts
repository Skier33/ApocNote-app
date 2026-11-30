import type { ClassNote } from '../types'

/**
 * PDF 导出：复用浏览器 / 系统的「打印 → 另存为 PDF」。
 * 阅读器已用 .kn-no-print 隐藏了侧栏与工具条，并用 .kn-print-area 约束打印区域，
 * 因此导出的就是所见即所得的排版结果（含当前所选风格）。
 *
 * 第二阶段可替换为服务端渲染（Puppeteer / WeasyPrint）生成真正的 PDF 文件下载。
 */
export function exportNoteAsPdf(note: ClassNote): void {
  const previous = document.title
  const restore = () => {
    document.title = previous
    window.removeEventListener('afterprint', restore)
  }
  document.title = `ApocNote_${note.courseName}_${note.title}`
  window.addEventListener('afterprint', restore)
  // 部分浏览器 print() 立即返回，兜底在下一帧恢复标题
  setTimeout(() => {
    if (document.title.startsWith('ApocNote_')) restore()
  }, 1200)
  window.print()
}
