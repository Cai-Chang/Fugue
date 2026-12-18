/* Fugue per-node host for the Apache-2.0 AIMixer editor. No public ComfyUI API. */
const scope=new URL(import.meta.url).pathname.replace(/\/ui\/[a-zA-Z0-9_.-]+$/,'');
const host=()=>window.FugueDirectorHosts?.get(scope);
export const app={
 registerExtension(){},
 get graph(){return host()?.graph||{_nodes:[],links:{},getNodeById(){return null}}},
 get canvas(){return {ds:{scale:1,offset:[0,0]},graph:this.graph,setDirty(){},setDirtyCanvas(){}}},
 queuePrompt(){return host()?.run?.()},
};
const events=new EventTarget();
export const api={
 apiURL(path){return scope+'/proxy'+path},
 fetchApi(path,options={}){return fetch(this.apiURL(path),{...options,headers:{'X-Music-Client':'web',...options.headers}})},
 addEventListener(...args){events.addEventListener(...args)},removeEventListener(...args){events.removeEventListener(...args)},
 dispatchEvent(event){return events.dispatchEvent(event)},
};
