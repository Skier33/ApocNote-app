import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import './index.css'
import App from './App'
import { ErrorBoundary } from './components/ui/ErrorBoundary'
import { usingMockApi } from './services/aiService'
import { storage } from './services/storageService'

// Mock 模式首次访问写入演示数据；真实模式绝不播种示例笔记 / 题目
if (usingMockApi) storage.seed()
else storage.purgeDemoData()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </ErrorBoundary>
  </StrictMode>,
)

// vvvvoyager and Skier
