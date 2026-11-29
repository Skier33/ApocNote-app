import { Route, Routes } from 'react-router-dom'
import { AppLayout } from './components/layout/AppLayout'
import { ToastProvider } from './components/ui/ToastProvider'
import { CoursesPage } from './pages/CoursesPage'
import { HomePage } from './pages/HomePage'
import { NotFoundPage } from './pages/NotFoundPage'
import { NotesPage } from './pages/NotesPage'
import { ProgressPage } from './pages/ProgressPage'
import { QuestionBankPage } from './pages/QuestionBankPage'
import { ReaderPage } from './pages/ReaderPage'
import { UploadPage } from './pages/UploadPage'

/**
 * 路由壳：所有页面各自独立，业务逻辑留在 pages/ 内。
 * ToastProvider 在最外层，任何页面都能调用 useToast()。
 */
export default function App() {
  return (
    <ToastProvider>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<HomePage />} />
          <Route path="upload" element={<UploadPage />} />
          <Route path="progress" element={<ProgressPage />} />
          <Route path="notes" element={<NotesPage />} />
          <Route path="notes/:noteId" element={<ReaderPage />} />
          <Route path="courses" element={<CoursesPage />} />
          <Route path="questions" element={<QuestionBankPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </ToastProvider>
  )
}
