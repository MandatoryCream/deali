import React from 'react'
import ReactDOM from 'react-dom/client'
import { App } from './App'
import './styles.css'

const authenticated = window.__DEALI_AUTH_MODE__ === true

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App authenticated={authenticated} />
  </React.StrictMode>,
)
