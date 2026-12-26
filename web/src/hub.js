import {computed, ref, shallowRef, watch} from 'vue'

const path = location.pathname.split('/')[1]
export const area = ['merchant', 'platform'].includes(path) ? path : 'public'
export const title = {public:'攀岩找馆', merchant:'商家工作台', platform:'平台治理'}[area]
document.title = 'ClimbHub · ' + title
const sessionKey = 'ch-reference-' + area
let token = sessionStorage.getItem(sessionKey)
export const actor = ref(null)
export const clock = ref({})
export const time = iso => iso?.replace('T', ' ').slice(0, 16)
export const roles = {USER:'岩友',OWNER:'主体负责人',SHOP:'门店管理',PLATFORM:'平台管理员'}
export const states = {OPEN:'计划开放',CLOSED:'不开放',RESET:'换线中',UNKNOWN:'待确认',UNUSED:'待激活',ACTIVE:'已激活',EXPIRED:'已过期',EXHAUSTED:'已用完'}
export const typeName = {SINGLE:'单次票',COUNT:'次数卡',TIME:'时间卡'}
export const disciplines = {BOULDER:'抱石',ROPE:'难度攀岩'}
export const splitTags = s => [...new Set(s.trim().split(/[、，,\s]+/).filter(Boolean))]
export const page = ref(location.hash.slice(1))
window.addEventListener('hashchange', () => {
  page.value = location.hash.slice(1)
  window.scrollTo({top:0, behavior:'instant'})
})
export const go = hash => { location.hash = hash }
export const toast = ref(null)
let timer
export function notify(text, error=false) {
  toast.value = {text, error}
  clearTimeout(timer)
  timer = setTimeout(() => toast.value = null, error ? 6000 : 3000)
}
export const pending = ref(0)
export function clearUser() {
  token = null
  actor.value = null
  sessionStorage.removeItem(sessionKey)
}
export async function api(path, body, query={}) {
  const qs = new URLSearchParams()
  for(const [k,v] of Object.entries(query)){
    if(v !== '' && v != null && v !== false) qs.set(k,v)
  }
  const headers = token ? { Authorization:'Bearer ' + token } : {}
  if(body) headers['Content-Type'] = 'application/json'
  pending.value++
  const sent = token
  try {
    const res = await fetch('/api' + path + (qs.size ? '?' + qs : ''), {
      method:body ? 'POST' : 'GET', headers, body:body ? JSON.stringify(body) : undefined,
      signal:AbortSignal.timeout(45000)
    })
    const data = await res.json().catch(() => null)
    if(res.status === 401 && sent && sent === token && path !== '/login') clearUser()
    if(!res.ok || data==null) throw new Error(data?.message || '服务暂时不可用，请稍后重试')
    return data
  } catch (e) {
    if(e.name==='TimeoutError') throw new Error('响应超时，请重试或刷新核对结果')
    if(e instanceof TypeError) throw new Error('连接失败，请检查服务后重试')
    throw e
  } finally { pending.value-- }
}
export async function login(fields) {
  const result = await api('/login', fields)
  const expected = {public:['USER'],merchant:['SHOP','OWNER'],platform:['PLATFORM']}
  if(!expected[area].includes(result.actor.role)) throw new Error('账号与当前入口不匹配')
  sessionStorage.setItem(sessionKey, result.token)
  token = result.token
  actor.value = result.actor
  notify('已登录 · ' + result.actor.name)
}
export async function logout() {
  try { await api('/logout', {}) } catch(e) {notify(e.message,true)}
  clearUser()
  go('')
}
export async function start() {
  clock.value = await api('/public/clock')
  if(token) actor.value = await api('/me')
}
export const busy = ref(false)
export const issue = ref('')
export const dialog = shallowRef('')
export function show(name) {
  issue.value = ''
  dialog.value = name
}
export async function submit(work, success='') {
  if(busy.value) return
  issue.value = ''
  busy.value = true
  try {
    await work()
    show('')
    if(success) notify(success)
  }catch(e){
    issue.value = e.message
    if(!dialog.value) notify(e.message,true)
  }finally{busy.value=false}
}
// Ignore superseded responses when filters or the current store change.
export function useQuery(source, load) {
  const data = ref(null), loading = ref(false), error = ref('')
  let generation = 0
  async function reload() {
    const seq = ++generation
    error.value = ''
    loading.value = true
    try {
      const value = await load()
      if(seq===generation) data.value = value
    }catch(e){
      if(seq===generation) {
        error.value=e.message
        data.value=null
      }
    }finally{
      if(seq===generation) loading.value=false
    }
  }
  watch(source, () => {data.value=null;reload()}, {immediate:true})
  return {data,loading,error,reload}
}
export const today = computed(() => clock.value.now?.slice(0,10) || '')
export function shift(date, days=0, months=0) {
  const d = new Date(date + 'T12:00:00Z')
  d.setUTCMonth(d.getUTCMonth()+months)
  d.setUTCDate(d.getUTCDate()+days)
  return d.toISOString().slice(0,10)
}
