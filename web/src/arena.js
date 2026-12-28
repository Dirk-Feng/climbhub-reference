// A read-only entry point for inspecting archived experiments without the demo services.
import {createApp} from 'vue'
import Arena from './agent/Arena.vue'
import './base.css'
import './public.css'

createApp(Arena,{standalone:true}).mount('#arena')
