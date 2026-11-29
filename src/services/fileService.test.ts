import { describe, expect, it } from 'vitest'
import { MAX_AUDIO_FILE_MB } from '../data/options'
import { mediaKindOf, validateDuration, validateFile } from './fileService'

/**
 * 第四阶段音频格式与大小限制：
 * 真实模式只收 MP3 / WAV / M4A / AAC / OGG / FLAC，拒绝视频，2GB / 12 小时；
 * Mock 模式保持原样（允许视频、512MB），避免破坏第一阶段的演示流程。
 */

function file(name: string, type: string, size = 1024): File {
  return new File([new Uint8Array(size)], name, { type })
}

describe('真实模式：仅音频', () => {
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

describe('Mock 模式保持原有行为', () => {
  it('仍然允许视频（第一阶段演示）', () => {
    expect(validateFile(file('class.mp4', 'video/mp4'), 'mock')).toBeNull()
    expect(mediaKindOf(file('class.mp4', 'video/mp4'))).toBe('video')
  })

  it('默认参数即 Mock，512MB 上限不变', () => {
    expect(validateFile(file('class.mp3', 'audio/mpeg'))).toBeNull()
    expect(validateFile(file('class.mp4', 'video/mp4'))).toBeNull()
    expect(validateDuration(12 * 60 * 60 + 1, 'mock')).toBeNull()
  })
})