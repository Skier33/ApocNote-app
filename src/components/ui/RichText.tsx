import { parseInline } from '../../utils/richtext'

/** 把 **加粗** / ==高亮== / $行内公式$ 渲染成 React 节点（无 HTML 注入） */
export function RichText({ text, className }: { text: string; className?: string }) {
  return <span className={className}>{parseInline(text)}</span>
}
