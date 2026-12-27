import {computed, ref} from 'vue'

const first = location.pathname.split('/')[1]
export const area = first === 'platform' || first === 'merchant' ? first : 'public'
export const title = {public:'攀岩找馆', merchant:'商家工作台', platform:'平台治理'}[area]
export const page = ref(location.hash.slice(1))

const publicPages = ['', 'chat', 'arena', 'wallet', 'visits', 'market', 'account', 'orders', 'messages'] as const
type Tab = typeof publicPages[number]
type Detail = 'shop' | 'product' | 'campaign' | 'order'
type Route = {name: Tab, id?: undefined} | {name: Detail, id:number}

function parse(path: string): Route {
  const detail = /^(shop|product|campaign|order)\/([1-9]\d*)$/.exec(path)
  if (detail && Number.isSafeInteger(+detail[2])) return {name: detail[1] as Detail, id: +detail[2]}
  return {name: publicPages.find(t => t===path) ?? ''}
}

export const route = computed(() => parse(page.value))

// Keep IDs in the fragment so refresh/back retain the same investigation.
// An account ID, shop ID and a sale ID can have identical numeric values.
const links:Record<string, string[]> = {
  shops:['org','shop'], accounts:['account'], market:['shop'],
  transactions:['shop','order'], operations:['order']
}
export const platformRoute = computed(() => {
  const [view, scope, raw, ...rest] = page.value.split('/')
  if (!rest.length && Object.hasOwn(links,view) && links[view].includes(scope) && /^[1-9]\d*$/.test(raw) && Number.isSafeInteger(+raw)) {
    return {view, scope, id:+raw}
  }
  return {view:page.value}
})
export const go = (hash: string) => { location.hash = hash }
document.title = 'ClimbHub · ' + title
window.addEventListener('hashchange', () => {
  page.value = location.hash.slice(1)
  window.scrollTo({top:0, behavior:'instant'})
})
