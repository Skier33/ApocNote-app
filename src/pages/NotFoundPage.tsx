import { Compass } from 'lucide-react'
import { ButtonLink } from '../components/ui/Button'
import { EmptyState } from '../components/ui/EmptyState'

export function NotFoundPage() {
  return (
    <div className="mx-auto max-w-[720px] px-4 py-16 sm:px-6">
      <p className="text-center text-[13px] font-semibold tracking-[0.2em] text-ink-400 uppercase">
        404
      </p>
      <h1 className="mt-2 text-center text-[24px] font-semibold tracking-tight text-ink-900">
        这个页面还没有内容
      </h1>
      <p className="mx-auto mt-2 max-w-md text-center text-[13.5px] leading-6 text-ink-500">
        地址可能来自旧的书签，或是笔记已经被删除。回到学习概览继续，或直接上传一节新课堂。
      </p>
      <div className="mt-6">
        <EmptyState
          icon={<Compass size={22} />}
          title="没有找到对应页面"
          desc="常用入口：学习概览、我的笔记、智能题库"
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <ButtonLink to="/">回到首页</ButtonLink>
              <ButtonLink to="/upload" variant="outline">
                上传课堂
              </ButtonLink>
            </div>
          }
        />
      </div>
    </div>
  )
}
