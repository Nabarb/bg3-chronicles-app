import './lib/boot'
import { mount } from 'svelte'
import './app.css'
import App from './App.svelte'
import { runSelftest } from './lib/selftest'

const app = mount(App, { target: document.getElementById('app')! })

if (new URLSearchParams(location.search).has('selftest')) void runSelftest()

export default app
