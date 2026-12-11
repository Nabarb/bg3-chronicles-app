// Spike M3-11, dev only: `npm run dev`, then http://localhost:5173/spikes/m3_11_timeline/
// Not part of the app build (vite builds only frontend/index.html).
import { mount } from 'svelte'
import '../../src/app.css'
import Spike from './Spike.svelte'

mount(Spike, { target: document.getElementById('app')! })
