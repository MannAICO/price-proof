import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/archivo/wdth.css'
import App from './App'
import Offers from './Offers'
import Review from './Review'
import './index.css'
import './site.css'

const Page = { '/review': Review, '/offers': Offers }[location.pathname] ?? App
createRoot(document.getElementById('root')!).render(<StrictMode><Page /></StrictMode>)
