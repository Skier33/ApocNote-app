import { demoNote } from '../data/mockNote'
import { demoQuestions } from '../data/mockQuestions'
import { mockCourses } from '../data/mockCourses'
import { pickTranscript } from '../data/transcripts'
import { extractQuestionsFromTranscript } from './classQuestionService'
import type {
  ClassNote,
  ExtractClassQuestionsRequest,
  GenerateNoteRequest,
  GenerateQuestionRequest,
  ApocNoteAIService,
  Question,
  TranscribeResult,
} from '../types'
import { sleep, uid } from '../utils/id'

/**
 * 模拟 AI 服务（第一阶段唯一实现）。
 *
 * 所有耗时都用 sleep 伪装成网络往返，返回结构严格满足 ApocNoteAIService，
 * 因此后续把 services/httpAiService.ts 打开即可平滑替换真实接口，
 * 页面与 hooks 不需要任何改动。
 */

/**
 * 简单伪转录：把转写稿按句切块流式抛出，模拟 ASR 的中间结果。
 * 转写稿按课程 / 文件名挑选，因此不同课程的课堂题目识别结果不同。
 */
export async function mockTranscribe(
  file: { duration: number; name?: string } | null,
  onChunk?: (preview: string) => void,
  hint?: { courseName?: string },
): Promise<TranscribeResult> {
  const base = pickTranscript(hint?.courseName, file?.name)
  const sentences = base.text.split(/(?<=[。！？；])/).filter(Boolean)
  let acc = ''
  for (const s of sentences) {
    await sleep(90)
    acc += s
    onChunk?.(acc)
  }
  return {
    ...base,
    duration: file?.duration || base.duration,
  }
}

function stripExtension(name: string): string {
  return name.replace(/\.[a-z0-9]+$/i, '').replace(/[-_]/g, ' ').trim()
}

/** 从文件名猜一个章节标题，让「新生成」的笔记看起来与上传内容相关 */
function guessTitle(file?: { name?: string } | null): string | null {
  if (!file?.name) return null
  const base = stripExtension(file.name)
  if (!base) return null
  return base.length > 26 ? `${base.slice(0, 26)}…` : base
}

function matchCourse(courseName: string) {
  const key = courseName.trim()
  return (
    mockCourses.find((c) => c.name === key) ??
    mockCourses.find((c) => key.includes(c.name) || c.name.includes(key))
  )
}

export async function mockGenerateNote(req: GenerateNoteRequest): Promise<ClassNote> {
  await sleep(600)
  const course = matchCourse(req.courseName)
  const today = new Date()
  const title = req.chapterLabel?.trim() || guessTitle(req.file) || demoNote.title
  // 课堂题目只认转录原文：没传进来时按课程 / 文件名取一份转写稿，绝不用笔记正文反推
  const source = req.transcript ?? pickTranscript(req.courseName, req.file?.name)
  return {
    ...demoNote,
    id: uid('note'),
    title,
    courseId: course?.id ?? `course-${uid('c').slice(4)}`,
    courseName: req.courseName.trim() || demoNote.courseName,
    teacher: course?.teacher ?? demoNote.teacher,
    chapterLabel: req.chapterLabel?.trim() || title,
    lessonDate: `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(
      today.getDate(),
    ).padStart(2, '0')}`,
    style: req.style,
    mode: req.mode,
    audioDuration: req.file?.duration || demoNote.audioDuration,
    source: req.file ?? demoNote.source,
    transcript: source.segments,
    classQuestions: extractQuestionsFromTranscript(source),
    createdAt: Date.now(),
    updatedAt: Date.now(),
  }
}

function shuffle<T>(list: T[]): T[] {
  const arr = [...list]
  for (let i = arr.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1))
    ;[arr[i], arr[j]] = [arr[j], arr[i]]
  }
  return arr
}

export async function mockGenerateQuestions(
  req: GenerateQuestionRequest,
): Promise<Question[]> {
  await sleep(750)
  const fromNote = demoQuestions.filter((q) => q.noteId === req.noteId)
  const pool = fromNote.length >= 4 ? fromNote : [...fromNote, ...shuffle(demoQuestions)]
  const typed = req.types.length ? pool.filter((q) => req.types.includes(q.type)) : pool
  const picked = (typed.length ? typed : pool).slice(0, Math.max(req.count, 4))
  // 模拟「重新生成」：题序与题目 id 每次不同，保证按钮有真实反馈
  return shuffle(picked).map((q) => ({ ...q, id: uid('q') }))
}

export const mockAiService: ApocNoteAIService = {
  transcribe: (file, onChunk, hint) => mockTranscribe(file, onChunk, hint),
  generateNote: mockGenerateNote,
  generateQuestions: mockGenerateQuestions,
  async extractClassQuestions(req: ExtractClassQuestionsRequest) {
    await sleep(400)
    return extractQuestionsFromTranscript(req.transcript)
  },
}
