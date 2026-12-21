import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import PublicOutlook from './PublicOutlook.jsx'

const isPublicOutlook = window.location.pathname.replace(/\/+$/, '') === '/outlook'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    {isPublicOutlook ? <PublicOutlook /> : <App />}
  </StrictMode>,
)
