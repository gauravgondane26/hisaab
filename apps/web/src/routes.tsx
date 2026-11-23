import type { RouteObject } from 'react-router'
import AppShell from './AppShell'
import DashboardPage from './pages/DashboardPage'
import DocumentPage from './pages/DocumentPage'
import ErrorPage from './pages/ErrorPage'
import EvalRunsPage from './pages/EvalRunsPage'
import QueuePage from './pages/QueuePage'

export const routes: RouteObject[] = [
  {
    path: '/',
    element: <AppShell />,
    errorElement: <ErrorPage />,
    children: [
      { index: true, element: <QueuePage /> },
      { path: 'documents/:documentId', element: <DocumentPage /> },
      { path: 'dashboard', element: <DashboardPage /> },
      { path: 'eval', element: <EvalRunsPage /> },
    ],
  },
]
