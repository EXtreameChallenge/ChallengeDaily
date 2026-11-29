import { StrictMode, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './pet.css'

import Pet from './components/Pet'
function PetApp() {
  const [visible] = useState(true)
  if (!visible) return null
  return <Pet />
}
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <PetApp />
  </StrictMode>,
)
