/** 轻量 className 合并，避免为 MVP 引入 clsx/tailwind-merge */
export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(' ')
}
