/* Offline cache for this GitHub Pages app, scoped to the current repository. */
const RELEASE='v2.7-release-1';
const CACHE='production-calculator-v27-release-1';
const FILES=['./','./index.html','./app.js','./icons.js','./production-details.js','./quick-notes.js','./styles.css','./brain.js','./brain.css','./manifest.webmanifest','./version.json','./assets/js-studio.png','./assets/prod-calc-qr.png','./assets/prod-calc-180.png','./assets/prod-calc-192.png','./assets/prod-calc-512.png'];
self.addEventListener('install',event=>{event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(FILES.map(path=>new Request(path,{cache:'reload'})))).then(()=>self.skipWaiting()));});
// Claim the existing application tabs before removing superseded release
// caches. A previously controlling worker may still be completing requests.
self.addEventListener('activate',event=>{
 event.waitUntil(self.clients.claim().then(()=>caches.keys()).then(keys=>
  Promise.all(keys.filter(key=>/^production-calculator-v\d+-release-\d+$/.test(key)&&key!==CACHE).map(key=>caches.delete(key)))));
});
self.addEventListener('fetch',event=>{
 const request=event.request;
 const url=new URL(request.url);
 if(request.method!=='GET'||url.origin!==self.location.origin||
    url.searchParams.has('refresh_check')||url.searchParams.has('update_check'))return;

 // Versioned assets for this release already have a verified install-time copy.
 // New release tags still go to the network when an older worker controls a tab.
 const cache=caches.open(CACHE);
 const releaseAsset= url.searchParams.get('v')==='27-release-1';
 const scope=new URL(self.registration.scope);
 const appNavigation=request.mode==='navigate'&&
  (url.pathname===scope.pathname||url.pathname===new URL('index.html',scope).pathname);
 const explicitRefresh=url.searchParams.has('updated')||url.searchParams.has('refresh');
 const installedShell=async()=> (await cache).match(new URL('index.html',scope));
 // Do not block navigation on a cache write or an indefinitely stalled fetch.
 // In particular, the old v2.6 updater leaves a cache-busting ?updated URL.
 const offlineCopy=async()=>{
  const stored=await cache;
  return (request.mode==='navigate'?
   await installedShell():
   await stored.match(request,{ignoreSearch:true}))||Response.error();
 };
 let cacheWrite=Promise.resolve();
 const response=(async()=>{
  // Installed app launches use the precached release shell immediately.
  // Release discovery is still network-only, and a deliberate update/refresh
  // navigation checks the server. Never mix a newer HTML shell into this cache.
  if(appNavigation&&!explicitRefresh){
   const installed=await installedShell();
   if(installed)return installed;
  }
  if(releaseAsset){
   const installed=await (await cache).match(request,{ignoreSearch:true});
   if(installed)return installed;
  }
  if(request.mode==='navigate'&&self.navigator.onLine===false)return offlineCopy();

  const deadline=new AbortController();
  let timeout;
  try{
   const result=await Promise.race([
    fetch(request,{signal:deadline.signal}),
    new Promise((_,reject)=>{timeout=setTimeout(()=>{
     deadline.abort();
     reject(new Error('Network deadline exceeded'));
    },4000);})
   ]);
   if(result.ok&&(!appNavigation||explicitRefresh)){
    const copy=result.clone();
    cacheWrite=cache.then(stored=>stored.put(request,copy)).catch(()=>{});
   }
   return result;
  }catch{
   return offlineCopy();
  }finally{
   clearTimeout(timeout);
  }
 })();
 event.respondWith(response);
 event.waitUntil(response.then(()=>cacheWrite).catch(()=>{}));

});

self.addEventListener('message',event=>{
 if(event.data?.type==='SKIP_WAITING')event.waitUntil(self.skipWaiting());
 // The controller, not the presence of a cache or a registration, proves
 // which release is actually serving the installed application.
 if(event.data?.type==='GET_OFFLINE_RELEASE'&&event.ports[0]){
  event.ports[0].postMessage({release:RELEASE,cache:CACHE});
 }
});
