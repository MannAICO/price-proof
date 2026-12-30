import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import Review from './Review'
import './index.css'

createRoot(document.getElementById('root')!).render(<StrictMode>{location.pathname === '/review' ? <Review /> : <App offers={location.pathname === '/offers'} />}</StrictMode>)
