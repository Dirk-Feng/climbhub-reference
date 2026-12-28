import {computed,reactive,ref,watch,type ComputedRef} from 'vue'
import {api,useQuery} from '../hub'
import type {Card} from '../market/types'

type Member={id:number,matchedCardId:number|null}
type Detail={id:number,name:string,joinedAt:string}
type Visit={id:number,shopId:number,shopName:string,cardId:number,memberId:number,name:string,
  usedAt:string,reversed:boolean,reversedAt:string|null,reason:string|null}
type Slice<T>={items:T[],next:number|null}

// Keep cursor boundaries only. Back navigation fetches fresh rows and never reuses another
// member's data or cursor. The server orders cards by order ID and visits by visit ID.
function useSlice<T>(route:ComputedRef<string|null>, card?:ComputedRef<number|null>){
  const cursors=ref<(number|null)[]>([null])
  const cardId=computed(()=>card?.value??null)
  watch([route,cardId],()=>{cursors.value=[null]})
  const query=useQuery([route,cardId,cursors],()=>route.value
    ? api<Slice<T>>(route.value,null,{before:cursors.value.at(-1),cardId:cardId.value,size:10})
    : null)
  const page=computed(()=>cursors.value.length)
  const more=computed(()=>query.data.value?.next!=null)
  function move(target:number){
    if(query.loading.value)return
    const next=query.data.value?.next
    if(target===page.value+1&&next!=null)cursors.value=[...cursors.value,next]
    if(target===page.value-1&&target>0)cursors.value=cursors.value.slice(0,target)
  }
  return reactive({...query,page,more,move})
}

export function useMemberFile(base:string, member:ComputedRef<Member|undefined>){
  const path=computed(()=>member.value?base+'/members/'+member.value.id:null)
  const historyMode=ref<'visits'|'reversals'>('visits')
  const allCards=ref(false)
  watch([path,()=>member.value?.matchedCardId],()=>{
    historyMode.value='visits'
    allCards.value=false
  })
  const profile=reactive(useQuery(path,()=>path.value?api<Detail>(path.value):null))
  const tickets=useSlice<Card>(computed(()=>path.value&&path.value+'/cards'),
    computed(()=>allCards.value?null:member.value?.matchedCardId??null))
  const log=useSlice<Visit>(computed(()=>path.value&&path.value+'/'+historyMode.value))
  async function refresh(){
    if(path.value)await Promise.all([tickets.reload(),log.reload()])
  }
  return {profile,tickets,log,historyMode,allCards,refresh}
}
