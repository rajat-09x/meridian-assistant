import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// Base styles load first so each page's stylesheet can override them.
import './styles.css'
import App from './App'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
