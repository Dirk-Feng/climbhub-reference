import {computed, ref, shallowRef, watch, type WatchSource} from 'vue'
import {area,page} from './routes'
export {area,go,page,route,title} from './routes'

export type Clock = {now:string, fixed:boolean}
export interface Actor {
  id:number
  name:string
  role:'OWNER'|'SHOP'|'PLATFORM'|'USER'
  orgId:number|null
  shopId:number|null
  mustChange:boolean
}

const sessionKey = 'ch-reference-' + area
let token = sessionStorage.getItem(sessionKey)
export const actor = ref<Actor|null>(null)
export const clock = ref<Clock>({now:'', fixed:true})
// Record the initial response before the user opens the lazy-loaded shop. Measuring
// from component mount would lose all elapsed time between sign-in and shopping.
let synchronizedAt = performance.now()
export const elapsed = () => clock.value.fixed ? 0 : performance.now() - synchronizedAt
async function syncClock() {
  const reading = await api<Clock>('/public/clock')
  synchronizedAt = performance.now()
  clock.value = reading
}
export const time = (iso?:string|null) => iso?.replace('T', ' ').slice(0, 16)
export const roles = {USER:'岩友',OWNER:'主体负责人',SHOP:'门店管理',PLATFORM:'平台管理员'}
export const states = {
  OPEN:'计划开放', CLOSED:'不开放', RESET:'换线中', UNKNOWN:'待确认',
  UNUSED:'待激活', ACTIVE:'已激活', EXPIRED:'已过期', EXHAUSTED:'已用完', NOT_YET_PURCHASED:'尚未生效'
}
export const typeName = {SINGLE:'单次票',COUNT:'次数卡',TIME:'时间卡'}
export const disciplines = {BOULDER:'抱石',ROPE:'难度攀岩'}
export const splitTags = (s:string) => [...new Set(s.trim().split(/[、，,\s]+/).filter(Boolean))]
export const toast = ref<{text:string,error:boolean}|null>(null)
let timer: ReturnType<typeof setTimeout>

export function notify(text:string, error=false) {
  toast.value = {text, error}
  clearTimeout(timer)
  timer = setTimeout(() => toast.value = null, error ? 6000 : 3000)
}

export const pending = ref(0)
export function clearUser() {
  token = null
  actor.value = null
  sessionStorage.removeItem(sessionKey)
  show('')
  toast.value=null
  // A delayed hashchange from the previous workspace must not close the next login form.
  if(location.hash) {
    history.replaceState(null,'',location.pathname+location.search)
    page.value=''
    window.scrollTo(0,0)
  }
}

export class ApiError extends Error {
  constructor(message:string, public status:number, public trace:string|null=null, public code?:string) {
    super(message + (trace ? ' · 请求 ' + trace : ''))
  }
}
export const errorText = (e:unknown) => e instanceof Error ? e.message : '服务暂时不可用，请稍后重试'
type Params = Record<string, string | number | boolean | null | undefined>

// Keep the credential in one module. Both JSON and streaming requests share expiry handling.
export async function request(path:string, body?:object|null, query:Params={}, options:{
  signal?:AbortSignal, sent?:string|null, method?:'PUT'|'DELETE'
}={}) {
  const {signal,sent=token,method=body?'POST':'GET'}=options
  const qs = new URLSearchParams()
  for(const [k,v] of Object.entries(query)){
    if(v !== '' && v != null && v !== false) qs.set(k,String(v))
  }
  const headers = new Headers()
  if (sent) headers.set('Authorization','Bearer ' + sent)
  if (body) headers.set('Content-Type','application/json')
  try {
    const res = await fetch('/api' + path + (qs.size ? '?' + qs : ''), {
      method, headers, body:body ? JSON.stringify(body) : undefined,
      cache:'no-store', signal:signal ?? AbortSignal.timeout(45000)
    })
    if(res.status === 401 && sent && sent === token && path !== '/login') clearUser()
    if(!res.ok) {
      const data = await res.json().catch(()=>null)
      throw new ApiError(data?.message || '服务暂时不可用，请稍后重试',res.status,res.headers.get('X-Request-Id'),data?.code)
    }
    return res
  } catch(e) {
    if(e instanceof Error && e.name==='TimeoutError') throw new ApiError('响应超时，请重试或刷新核对结果',0)
    if(e instanceof TypeError) throw new ApiError('连接失败，请检查服务后重试',0)
    throw e
  }
}

export async function api<T>(path:string, body?:object|null, query:Params={}):Promise<T> {
  pending.value++
  try {
    const res = await request(path,body,query)
    const data = await res.json().catch(()=>null)
    if(data==null) throw new ApiError('响应不完整，请刷新核对结果',0)
    return data
  } finally { pending.value-- }
}

export async function login(fields:{username:string,password?:string}) {
  const result = await api<{token:string,actor:Actor}>('/login', fields)
  const expected = {public:['USER'],merchant:['SHOP','OWNER'],platform:['PLATFORM']}
  if(!expected[area].includes(result.actor.role)) {
    // A valid password on the wrong portal may already have created a server session.
    await request('/logout',{}, {}, {signal:AbortSignal.timeout(5000),sent:result.token}).catch(()=>undefined)
    throw new Error('账号与当前入口不匹配')
  }
  sessionStorage.setItem(sessionKey, result.token)
  token = result.token
  actor.value = result.actor
  notify('已登录 · ' + result.actor.name)
}

export async function logout() {
  const sent=token
  if(!sent)return
  // Reset local state synchronously. Only this one request can use the retired token.
  clearUser()
  try { await request('/logout', {}, {}, {sent,signal:AbortSignal.timeout(5000)}) }
  catch(e) {
    if(!token)notify('本机已退出，服务端注销未确认。'+errorText(e),true)
  }
}

export async function start() {
  await syncClock()
  if(!clock.value.fixed) {
    // There is a single clock for this page, even when Market is kept alive underneath a detail.
    setInterval(()=>{if(!document.hidden)syncClock().catch(()=>undefined)},60000)
  }
  if(token) actor.value = await api<Actor>('/me')
}

export const busy = ref(false)
export const issue = ref('')
export const dialog = shallowRef('')
export function show(name:string) {
  issue.value = ''
  dialog.value = name
}

export async function submit(work:()=>Promise<unknown>, success='') {
  if(busy.value) return
  issue.value = ''
  busy.value = true
  try {
    await work()
    show('')
    if(success) notify(success)
  }catch(e){
    issue.value = errorText(e)
    if(!dialog.value) notify(errorText(e),true)
  }finally{busy.value=false}
}

// Ignore superseded responses when filters or the current store change.
export function useQuery<T>(source:WatchSource|WatchSource[], load:()=>Promise<T>|null) {
  const data = shallowRef<T|null>(null), loading = ref(false), error = ref('')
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
        error.value=errorText(e)
        data.value=null
      }
    }finally{
      if(seq===generation) loading.value=false
    }
  }
  watch(source, (_,__,onCleanup) => {
    // Invalidate in-flight results on unmount as well as filter or identity changes.
    onCleanup(()=>{generation++})
    data.value=null
    reload()
  }, {immediate:true})
  return {data,loading,error,reload}
}

export const today = computed(() => clock.value.now?.slice(0,10) || '')
export function shift(date:string, days=0, months=0) {
  const d = new Date(date + 'T12:00:00Z')
  d.setUTCMonth(d.getUTCMonth()+months)
  d.setUTCDate(d.getUTCDate()+days)
  return d.toISOString().slice(0,10)
}
