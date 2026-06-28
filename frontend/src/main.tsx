import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { WebSocketProvider } from './contexts/WebSocketContext'
import { AppLayout } from './layouts/AppLayout'
import DashboardPage from './pages/DashboardPage'
import DataManagerPage from './pages/DataManagerPage'
import AnalyticsPage from './pages/AnalyticsPage'
import ChartsPage from './pages/ChartsPage'
import ReviewsPage from './pages/ReviewsPage'
import BacktestPage from './pages/BacktestPage'
import OptionsFlowPage from './pages/OptionsFlowPage'
import './index.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <WebSocketProvider>
        <Routes>
          <Route element={<AppLayout />}>
            <Route index element={<DashboardPage />} />
            <Route path="data" element={<DataManagerPage />} />
            <Route path="analytics" element={<AnalyticsPage />} />
            <Route path="charts" element={<ChartsPage />} />
            <Route path="reviews" element={<ReviewsPage />} />
            <Route path="backtest" element={<BacktestPage />} />
            <Route path="options-flow" element={<OptionsFlowPage />} />
          </Route>
        </Routes>
      </WebSocketProvider>
    </BrowserRouter>
  </React.StrictMode>,
)
