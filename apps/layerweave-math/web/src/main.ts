import { createApp } from 'vue'
import '@fontsource-variable/noto-sans-sc'
import '@fontsource-variable/jetbrains-mono'
import 'katex/dist/katex.min.css'
import './style.css'
import App from './App.vue'
import Board from './Board.vue'
if (location.pathname === '/_snapshot') {
  fetch('/_scene')
    .then((r) => r.json())
    .then(({ page, aim }) => {
      createApp(Board, { page, space: 'main', print: true, aim }).mount('#app')
    })
} else createApp(App).mount('#app')
