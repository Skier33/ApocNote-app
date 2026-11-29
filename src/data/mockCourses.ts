import type { Course } from '../types'

export const mockCourses: Course[] = [
  {
    id: 'course-math',
    name: '高等数学（上）'
    teacher: '王振宇',
    code: 'MATH101',
    accent: 'blue',
    lessonCount: 48,
    category: '理工基础',
  },
  {
    id: 'course-ds',
    name: '数据结构与算法',
    teacher: '李慧敏',
    code: 'CS201',
    accent: 'violet',
    lessonCount: 42,
    category: '计算机核心',
  },
  {
    id: 'course-english',
    name: '大学英语（三）',
    teacher: 'Sarah Chen',
    code: 'ENG103',
    accent: 'emerald',
    lessonCount: 36,
    category: '公共课',
  },
  {
    id: 'course-physics',
    name: '大学物理（力学）',
    teacher: '赵国强',
    code: 'PHYS102',
    accent: 'amber',
    lessonCount: 40,
    category: '理工基础',
  },
  {
    id: 'course-econ',
    name: '微观经济学',
    teacher: '陈立',
    code: 'ECON101',
    accent: 'rose',
    lessonCount: 32,
    category: '经管通识',
  },
  {
    id: 'course-history',
    name: '中国近现代史纲要',
    teacher: '孙雅琪',
    code: 'HIS105',
    accent: 'cyan',
    lessonCount: 28,
    category: '人文素养',
  },
]
