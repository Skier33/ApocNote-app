import { describe, expect, it } from 'vitest'
import { MAX_AUDIO_FILE_MB, MAX_VIDEO_FILE_MB } from '../data/options'
import { mediaKindOf, validateDuration, validateFile } from './fileService'

/**
 * 第四阶段音视频格式与大小限制：
 * 音频入口只收 MP3 / WAV / M4A / AAC / OGG / FLAC（2GB / 12 小时）；
 * 视频入口只收 MP4 / MOV / M4V / WEBM（1GB / 4 小时，仅提取音轨）；
 * Mock 模式沿用同一套入口划分，但上限为 512MB。
 */

function file(name: string, type: string, size = 1024): File {
  return new File([new Uint8Array(size)], name, { type })
}

describe('真实模式：音频入口', () => {
  it.each([
    ['lecture.mp3', 'audio/mpeg'],
    ['lecture.wav', 'audio/wav'],
    ['lecture.m4a', 'audio/mp4'],
    ['lecture.aac', 'audio/aac'],
    ['lecture.ogg', 'audio/ogg'],
    ['lecture.flac', 'audio/flac'],
    ['LECTURE.MP3', 'audio/mpeg'],
    // 浏览器的常见标注：.m4a 被标成 video/mp4，后端同样允许
    ['recording.m4a', 'video/mp4'],
  ])('接受 %s', (name, type) => {
    expect(validateFile(file(name, type), 'real')).toBeNull()
  })

  it('拒绝视频扩展名 / 视频 MIME', () => {
    expect(validateFile(file('class.mp4', 'video/mp4'), 'real')).toContain('只接受音频')
    expect(validateFile(file('class.mov', 'video/quicktime'), 'real')).toContain('只接受音频')
    expect(validateFile(file('class.mp3', 'video/mp4'), 'real')).toContain('只接受音频')
  })

  it('拒绝不在白名单的扩展名（即使 MIME 是 audio）', () => {
    expect(validateFile(file('class.weba', 'audio/webm'), 'real')).toContain('不支持的音频格式')
    expect(validateFile(file('class.txt', 'text/plain'), 'real')).toContain('不支持的音频格式')
  })

  it('拒绝空文件与超过 2GB 的文件', () => {
    expect(validateFile(file('empty.mp3', 'audio/mpeg', 0), 'real')).toContain('文件为空')
    const over = {
      name: 'huge.mp3',
      type: 'audio/mpeg',
      size: MAX_AUDIO_FILE_MB * 1024 * 1024 + 1,
    } as File
    expect(validateFile(over, 'real')).toContain('2GB')
  })

  it('时长超过 12 小时拒绝；读不到时长（0）交给服务端', () => {
    expect(validateDuration(12 * 60 * 60 + 1, 'real')).toContain('12 小时')
    expect(validateDuration(12 * 60 * 60, 'real')).toBeNull()
    expect(validateDuration(0, 'real')).toBeNull()
  })
})

describe('真实模式：视频入口（仅提取音轨）', () => {
  it.each([
    ['class.mp4', 'video/mp4'],
    ['class.mov', 'video/quicktime'],
    ['class.m4v', 'video/x-m4v'],
    ['class.webm', 'video/webm'],
    ['CLASS.MP4', 'video/mp4'],
    // 部分系统 / 浏览器取不到 MIME
    ['class.mp4', ''],
    ['class.mp4', 'application/octet-stream'],
    ['class.mp4', 'application/mp4'],
  ])('接受 %s（%s）', (name, type) => {
    expect(validateFile(file(name, type), 'real', 'video')).toBeNull()
  })

  it('拒绝音频扩展名 / 非视频 MIME', () => {
    expect(validateFile(file('class.mp3', 'audio/mpeg'), 'real', 'video')).toContain(
      '当前为课堂视频',
    )
    expect(validateFile(file('class.mp3', 'audio/mpeg'), 'real', 'video')).toContain(
      '.mp4',
    )
    expect(validateFile(file('class.mp4', 'audio/mpeg'), 'real', 'video')).toContain(
      '不是受支持的视频类型',
    )
    expect(validateFile(file('class.mp4', 'text/plain'), 'real', 'video')).toContain(
      '不是受支持的视频类型',
    )
  })

  it('拒绝空文件与超过 1GB 的视频', () => {
    expect(validateFile(file('empty.mp4', 'video/mp4', 0), 'real', 'video')).toContain(
      '文件为空',
    )
    const over = {
      name: 'huge.mp4',
      type: 'video/mp4',
      size: MAX_VIDEO_FILE_MB * 1024 * 1024 + 1,
    } as File
    expect(validateFile(over, 'real', 'video')).toContain('1GB')
  })

  it('时长超过 4 小时拒绝；读不到时长（0）交给服务端', () => {
    expect(validateDuration(4 * 60 * 60 + 1, 'real', 'video')).toContain('4 小时')
    expect(validateDuration(4 * 60 * 60, 'real', 'video')).toBeNull()
    expect(validateDuration(0, 'real', 'video')).toBeNull()
  })
})

describe('Mock 模式：入口划分与 512MB 上限', () => {
  it('音频入口只收音频，视频提示使用视频入口', () => {
    expect(validateFile(file('class.mp3', 'audio/mpeg'), 'mock')).toBeNull()
    expect(validateFile(file('class.mp4', 'video/mp4'), 'mock')).toContain('不支持的音频格式')
  })

  it('视频入口收视频，文件只在本地读取', () => {
    expect(validateFile(file('class.mp4', 'video/mp4'), 'mock', 'video')).toBeNull()
    expect(validateFile(file('class.mov', 'video/quicktime'), 'mock', 'video')).toBeNull()
    expect(validateFile(file('class.mp3', 'audio/mpeg'), 'mock', 'video')).toContain(
      '当前为课堂视频',
    )
    const over = {
      name: 'huge.mp4',
      type: 'video/mp4',
      size: 512 * 1024 * 1024 + 1,
    } as File
    expect(validateFile(over, 'mock', 'video')).toContain('512MB')
  })

  it('默认参数即 Mock 音频入口', () => {
    expect(validateFile(file('class.mp3', 'audio/mpeg'))).toBeNull()
    expect(validateFileDurationDefault()).toBeNull()
  })

  it('mediaKindOf 按扩展名 / MIME 识别视频', () => {
    expect(mediaKindOf(file('class.mp4', 'video/mp4'))).toBe('video')
    expect(mediaKindOf(file('class.mov', ''))).toBe('video')
    expect(mediaKindOf(file('class.mp3', 'audio/mpeg'))).toBe('audio')
    expect(mediaKindOf(file('lecture.m4a', 'video/mp4'))).toBe('audio')
  })
})

function validateFileDurationDefault(): string | null {
  return validateDuration(12 * 60 * 60 + 1, 'mock')
}
