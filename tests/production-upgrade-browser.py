"""Verify the official v2.6 Release 1 -> v2.7 Release 1 upgrade, not TEST."""
import argparse
import hashlib
import io
import json
import tarfile
from time import monotonic
from http.server import ThreadingHTTPServer
from pathlib import Path
from runpy import run_path
from ssl import SSLContext, PROTOCOL_TLS_SERVER
from subprocess import run
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "1df229eb4bf23f8e6e828b2b12412dba61755ee3"
OLD_CACHE = "production-calculator-v26-release-1"
NEW_CACHE = "production-calculator-v27-release-1"
TEST_CACHE = "production-calculator-v26-test-build-73-phase1-2-v1"
suite = run_path(str(Path(__file__).with_name("production-details-browser.py")))
PREF, SAVED = suite["PREF"], suite["SAVED"]
SETTINGS = "production-calculator-v22-settings"
HISTORY = "production-calculator-v23-history"
BRAIN = "production-calculator-v23-brain-records"
DRAFT = "production-calculator-quick-seed-draft-v1"
ORDERS = "production-calculator-quick-seed-saved-orders-v1"
DISMISS = "production-calculator-install-banner-dismissed"
KEYS = [PREF, SAVED, SETTINGS, HISTORY, BRAIN, DRAFT, ORDERS, DISMISS]

ASSETS = ["index.html", "app.js", "icons.js", "production-details.js",
          "quick-notes.js", "styles.css", "brain.js", "brain.css", "version.json"]
EXPECTED = {path: hashlib.sha256((ROOT/path).read_bytes()).hexdigest() for path in ASSETS}
CONTROLLER_IDENTITY = """async ([old,current,other]) => {
  const workers=navigator.serviceWorker;
  const w=workers.controller;
  const settled=r=>r?.active===w&&w?.state==='activated'&&!r.installing&&!r.waiting;
  if(!settled(await workers.getRegistration()))return null;
  const identity=await new Promise(resolve=>{
    const ch=new MessageChannel();
    const done=value=>{clearTimeout(timer);ch.port1.close();resolve(value);};
    const timer=setTimeout(()=>done(null),650);
    ch.port1.onmessage=e=>done(e.data);
    try{w.postMessage({type:'GET_OFFLINE_RELEASE'},[ch.port2]);}catch{done(null);}
  });
  if(identity?.release!=='v2.7-release-1'||identity.cache!==current)return null;
  const cacheKeys=await caches.keys();
  if(!cacheKeys.includes(current)||cacheKeys.includes(old)||!cacheKeys.includes(other))return null;
  if(document.documentElement.dataset.offlineRelease!==identity.release)return null;
  if(w!==workers.controller||!settled(await workers.getRegistration()))return null;
  return {release:identity.release,cache:identity.cache,scriptURL:w.scriptURL,
    activated:true,oldRemoved:true,testRetained:true};
}"""
def wait_for_observation(page, expression, arg, stage, timeout=30):
    # evaluate explicitly awaits the JavaScript promise. A truthy promise
    # handle is not sufficient evidence of a successful asynchronous check.
    deadline=monotonic()+timeout
    while monotonic()<deadline:
        value=page.evaluate(expression,arg)
        if value:
            return value
        page.wait_for_timeout(250)
    raise AssertionError(f"{stage}: condition did not settle within {timeout} seconds")

def verify_controller(page, stage):
    try:
        # Return the identity from the SAME settled observation. Querying a
        # second time could observe an entirely different, activating worker.
        identity=wait_for_observation(page,CONTROLLER_IDENTITY,
            [OLD_CACHE,NEW_CACHE,TEST_CACHE],stage)
        assert identity["release"]=="v2.7-release-1" and identity["cache"]==NEW_CACHE,identity
        assert identity["activated"] and identity["oldRemoved"] and identity["testRetained"],identity
        print(f"{stage}: verified settled controlling worker identity={identity}",flush=True)
    except Exception:
        diagnostic=page.evaluate("""async () => {
          const r=await navigator.serviceWorker.getRegistration();
          const info=async w=>{
            if(!w)return null;
            const identity=await new Promise(resolve=>{
              const ch=new MessageChannel();
              const done=value=>{clearTimeout(timer);ch.port1.close();resolve(value);};
              const timer=setTimeout(()=>done(null),1000);
              ch.port1.onmessage=e=>done(e.data);
              try{w.postMessage({type:'GET_OFFLINE_RELEASE'},[ch.port2]);}catch(e){done({error:String(e)});}
            });
            return {url:w.scriptURL,state:w.state,identity};
          };
          return {controller:await info(navigator.serviceWorker.controller),
            active:await info(r?.active),waiting:await info(r?.waiting),installing:await info(r?.installing),
            scope:r?.scope,caches:await caches.keys(),
            scripts:Array.from(document.scripts,s=>s.src).filter(Boolean),
            offlineRelease:document.documentElement.dataset.offlineRelease};
        }""")
        print(f"{stage}: unable to verify controller: {diagnostic}",flush=True)
        raise

def assert_network_unavailable(page, stage):
    # Version discovery explicitly bypasses SW caching. The server is also
    # refusing requests, so this must reject, not return a cached response.
    result=page.evaluate("""async ()=>{
      const abort=new AbortController();
      const timer=setTimeout(()=>abort.abort(),5000);
      try {
        const response=await fetch('./version.json?update_check=offline-proof-'+Date.now(),
          {cache:'no-store',signal:abort.signal});
        return {rejected:false,status:response.status,online:navigator.onLine};
      } catch(e) {
        return {rejected:e.name!=='AbortError',error:String(e),online:navigator.onLine};
      } finally {clearTimeout(timer);}
    }""")
    assert result["rejected"], (stage,result)
    print(f"{stage}: uncached network request rejected; browser signal={result['online']}",flush=True)


def confirm_offline_target(page, cdp, stage):
    # After a cross-document navigation Chromium may reset the renderer's
    # navigator.onLine signal independently of the context's network block.
    # Verify the real network block first, then reapply CDP's offline state
    # to that actual renderer; never change navigator or app code in JS.
    assert_network_unavailable(page,stage)
    if page.evaluate("navigator.onLine"):
        cdp.send("Network.emulateNetworkConditions",{
            "offline":True,"latency":0,"downloadThroughput":0,"uploadThroughput":0,
            "connectionType":"none"})
        if page.evaluate("navigator.onLine"):
            cdp.send("Network.overrideNetworkState",{
                "offline":True,"latency":0,"downloadThroughput":0,"uploadThroughput":0,
                "connectionType":"none"})
    page.wait_for_function("!navigator.onLine",timeout=8000)
    assert_network_unavailable(page,stage+" after target offline confirmation")


def verify(browser, url, state, baseline, lang):
    state.update(root=baseline, offline=False)
    es = lang == "es"
    with browser.new_context(viewport={"width":390,"height":844},
          is_mobile=True, has_touch=True, ignore_https_errors=True) as ctx:
        # Only seed a clean baseline once. Do not re-inject data after an upgrade
        # (that would mask storage loss). Saved orders and draft are made by the old UI.
        initial = {PREF:{"language":lang,"theme":"light" if es else "dark","color":"blue"},
                   SETTINGS:{"1|normalCorn|commercial":{"over":1.25,"chem":0}},
                   BRAIN:{"hangman":{"played":3,"wins":2}}}
        page = ctx.new_page()
        page.add_init_script(f"""if (!sessionStorage.getItem('production-upgrade-fixture')) {{
          for (const [k,v] of Object.entries({json.dumps(initial)})) localStorage.setItem(k,JSON.stringify(v));
          localStorage.setItem({json.dumps(DISMISS)},'yes');
          sessionStorage.setItem('production-upgrade-fixture','yes');
        }}""")
        page.set_default_timeout(12000)
        get = lambda ident: page.locator("#" + ident)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        worker_events=[]
        diagnostic_cdp=ctx.new_cdp_session(page)
        def record_worker_versions(event):
            for version in event.get("versions",[]):
                item={k:version.get(k) for k in ("versionId","scriptURL","status","runningStatus","controlledClients")}
                if len(worker_events)<80 and item not in worker_events:
                    worker_events.append(item)
        diagnostic_cdp.on("ServiceWorker.workerVersionUpdated",record_worker_versions)
        diagnostic_cdp.send("ServiceWorker.enable")
        snapshot = lambda: page.evaluate("keys=>Object.fromEntries(keys.map(k=>[k,localStorage.getItem(k)]))",KEYS)
        page.goto(url)
        expect(get("whatsNewTitle")).to_contain_text("v2.6")
        get("whatsNewClose").click()
        wait_for_observation(page,"""async key=>{
          const c=navigator.serviceWorker.controller,r=await navigator.serviceWorker.getRegistration();
          return c?.state==='activated'&&r?.active===c&&!r.installing&&!r.waiting&&await caches.has(key);
        }""",OLD_CACHE,f"{lang} deployed v2.6 baseline")

        # Save a real legacy calculation from every supported existing line.
        for line in ("1","3","4","leg","standalone"):
            page.locator(f'[data-line="{line}"]').click()
            if line in ("3","4"):
                page.locator('[data-mode="pack"]').click()
            get("packUnit").select_option("KG")
            get("packSize").fill("10")
            get("ea").fill("3")
            get("calcId").fill("Legacy " + line)
            expect(get("totalKg")).not_to_have_text("—")
            get("save").click()
            expect(get("savedList")).to_contain_text("Legacy " + line)
            get("homeShortcut").click()

        get("quickHome").click()
        for key in ("2","+","3","="):
            page.locator(f'#quick [data-key="{key}"]').click()
        get("quickHomeButton").click()
        get("quickSeedHome").click()
        page.locator('[data-qs-unit="KG"]').click()
        for ident, value in {"qsSize":"10","qsEa":"3","qsOver":"1",
                             "qsChem":"1","qsSamples":"0","qsTare":"0.250",
                             "qsAvailable":"32","qsOrderName":"Legacy Quick Seed"}.items():
            get(ident).fill(value)
        expect(get("qsTotalKg")).not_to_have_text("—")
        get("qsSaveOrder").click()
        expect(get("qsSavedOrders")).to_contain_text("Legacy Quick Seed")
        # A distinct unsaved draft proves it is not simply restored from the saved order.
        # The old editor moves the caret to the end on focus/click. Establish
        # focus first, then select and replace using actual keyboard input.
        quantity = get("qsEa")
        expect(quantity).to_have_value("3")
        quantity.click()
        quantity.press("Control+a")
        quantity.press("Backspace")
        expect(quantity).to_have_value("")
        quantity.press("4")
        expect(quantity).to_have_value("4")
        page.wait_for_function(
            "key=>JSON.parse(localStorage.getItem(key))?.fields?.qsEa==='4'",
            arg=DRAFT,
        )
        get("homeShortcut").click()
        before = snapshot()
        assert all(before.values()), before
        assert len(json.loads(before[SAVED])) == 5
        assert json.loads(before[DRAFT])["fields"]["qsEa"] == "4", before[DRAFT]
        assert json.loads(before[ORDERS])[0]["fields"]["qsEa"] == "3", before[ORDERS]
        assert json.loads(before[HISTORY]), "No old calculator history created"

        # A newly activated PRODUCTION worker must not discard a TEST cache.
        page.evaluate("key=>caches.open(key).then(()=>true)", TEST_CACHE)
        state["root"] = ROOT
        page.evaluate("window.dispatchEvent(new Event('online'))")
        expect(get("updateBanner")).to_be_visible()
        expect(get("updateNowBtn")).to_have_text("Actualizar ahora" if es else "Update Now")
        with page.expect_navigation(wait_until="load",timeout=30000):
            get("updateNowBtn").click()
        expect(get("whatsNewTitle")).to_have_text("Novedades · v2.7 Release 1" if es else "What's New · v2.7 Release 1")
        expect(page.locator(".whatsNewVersion")).to_contain_text("v2.7 · Release 1")
        get("whatsNewClose").click()
        expect(page).to_have_title("Prod Calc · v2.7")
        expect(page.locator(".testEnvironmentBanner")).to_have_count(0)
        expect(page.locator('[data-line="bulk"] small')).to_have_text("Solo empaque" if es else "Pack Only")
        try:
            verify_controller(page,f"{lang} online after upgrade")
        except Exception:
            print(f"{lang}: worker lifecycle={json.dumps(worker_events)}; pageerrors={errors}",flush=True)
            raise
        finally:
            diagnostic_cdp.detach()
        after = snapshot()
        # Existing data may gain explicit tare-unit metadata when QS is opened.
        for key in KEYS:
            assert after[key] == before[key], (key, before[key], after[key])

        # Check the actual installed cache, not merely its name. The legacy
        # updater navigates to a URL with ?updated=; a fresh PWA launch uses /.
        cached = page.evaluate("""async ([key,base])=>{
          const c=await caches.open(key);
          const result={};
          for(const path of ['./','./index.html','./app.js','./icons.js',
              './production-details.js','./quick-notes.js','./styles.css',
              './brain.js','./brain.css','./version.json']){
            const r=await c.match(new URL(path,base));
            const data=r?await r.clone().arrayBuffer():null;
            result[path]=r?{ok:r.ok,bytes:data.byteLength,
              sha256:Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),x=>x.toString(16).padStart(2,'0')).join(''),
              current:path==='./index.html'||path==='./'?(await r.text()).includes('Prod Calc · v2.7'):
                path==='./version.json'?(await r.json()).build==='v2.7-release-1':true}:null;
          }
          return result;
        }""", [NEW_CACHE,url])
        print(f"{lang}: online upgrade and all original storage bytes preserved; cache={cached}; update URL={page.url}",flush=True)
        assert all(r and r["ok"] and r["bytes"]>0 and r["current"] for r in cached.values()),cached
        for path,asset in cached.items():
            assert asset["sha256"]==EXPECTED["index.html" if path=="./" else path.removeprefix("./")],(path,asset)

        # Distinguish service-worker cache reads, document commit and load
        # completion. Capture failed resource and navigation details in CI.
        events=[]
        def record(kind, *parts):
            if len(events)<160:
                events.append([kind,*parts])
        ctx.on("request",lambda req:record("request",req.method,req.url,req.resource_type))
        ctx.on("response",lambda res:record("response",res.status,res.url,res.from_service_worker))
        ctx.on("requestfailed",lambda req:record("failed",req.url,req.failure))
        # A fresh app launch and the legacy ?updated reload are both mandatory.
        # A probe is additional diagnostic evidence, not a substitute.
        reopened=ctx.new_page()
        reopened.on("pageerror",lambda e:errors.append(str(e)))
        reopened.on("console",lambda msg:record("console",msg.type,msg.text) if msg.type in ("error","warning") else None)
        cdp=ctx.new_cdp_session(reopened)
        cdp.send("Network.enable")
        cdp.send("Page.enable")
        cdp.on("Network.requestWillBeSent",lambda e:record("cdp-request",e.get("type"),e["request"]["url"]))
        cdp.on("Network.responseReceived",lambda e:record("cdp-response",e.get("type"),e["response"]["url"],e["response"].get("fromServiceWorker")))
        cdp.on("Network.loadingFailed",lambda e:record("cdp-failed",e.get("type"),e.get("errorText")))
        cdp.on("Page.domContentEventFired",lambda e:record("cdp-domcontentloaded"))
        # Open an empty tab before disconnecting, so Chromium applies offline
        # emulation to both targets. No app page or fixture is loaded here.
        assert reopened.url=="about:blank", reopened.url
        state["offline"] = True
        ctx.set_offline(True)
        page.wait_for_function("!navigator.onLine")
        reopened.wait_for_function("!navigator.onLine")
        verify_controller(page,f"{lang} offline before navigation")
        assert_network_unavailable(page,f"{lang} offline before navigation")
        probe=page.evaluate("""async ([base,names])=>{
          const versioned=['app.js','icons.js','production-details.js','quick-notes.js','styles.css','brain.js','brain.css'];
          return await Promise.all(names.map(async path=>{
            const url=new URL(path,base);
            if(versioned.includes(path))url.searchParams.set('v','27-release-1');
            let timer;
            try {
              return await Promise.race([
                fetch(url,{cache:'no-store'}).then(async r=>{
                  const data=await r.arrayBuffer();
                  const sha256=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),x=>x.toString(16).padStart(2,'0')).join('');
                  return {path,ok:r.ok,bytes:data.byteLength,sha256};
                }),
                new Promise(resolve=>{timer=setTimeout(()=>resolve({path,error:'timeout'}),8500)})
              ]);
            } catch(e) {return {path,error:String(e)};}
            finally {clearTimeout(timer);}
          }));
        }""",[url,ASSETS])
        print(f"{lang}: offline controlled-page asset probe={probe}",flush=True)
        assert all(r.get("ok") and r.get("bytes",0)>0 and r.get("sha256")==EXPECTED[r["path"]] for r in probe),probe
        try:
            launch=reopened.goto(url,wait_until="commit",timeout=20000)
            assert launch and launch.from_service_worker
            print(f"{lang}: fresh offline navigation committed; status={launch.status}",flush=True)
            reopened.wait_for_load_state("domcontentloaded",timeout=15000)
            expect(reopened).to_have_title("Prod Calc · v2.7")
            verify_controller(reopened,f"{lang} fresh offline launch")
            confirm_offline_target(reopened,cdp,f"{lang} fresh offline launch")
            offline_data=reopened.evaluate("keys=>Object.fromEntries(keys.map(k=>[k,localStorage.getItem(k)]))",KEYS)
            for key in KEYS:
                assert offline_data[key]==after[key], (key,after[key],offline_data[key])
            print(f"{lang}: offline fresh launch passed with original data",flush=True)
        except Exception:
            print(f"{lang}: offline launch diagnostics: {json.dumps(events,ensure_ascii=False)}",flush=True)
            raise
        finally:
            reopened.close()
        try:
            response = page.reload(wait_until="commit",timeout=20000)
            assert response and response.from_service_worker
            print(f"{lang}: legacy update URL offline reload committed",flush=True)
            page.wait_for_load_state("domcontentloaded",timeout=15000)
        except Exception:
            print(f"{lang}: offline reload failure; page={page.url}; events={json.dumps(events,ensure_ascii=False)}",flush=True)
            raise
        verify_controller(page,f"{lang} offline reload")
        expect(page).to_have_title("Prod Calc · v2.7")
        reload_cdp=ctx.new_cdp_session(page)
        confirm_offline_target(page,reload_cdp,f"{lang} offline reload")
        assert page.evaluate("key=>JSON.parse(localStorage.getItem(key)).language",PREF)==lang
        page.locator('[data-line="1"]').click()
        expect(get("savedList")).to_contain_text("Legacy 1")
        get("savedList").locator(".load").click()
        expect(get("calcId")).to_have_value("Legacy 1")
        expect(get("packSize")).to_have_value("10")
        expect(get("ea")).to_have_value("3")
        expect(get("totalKg")).not_to_have_text("—")
        get("homeShortcut").click()
        get("quickSeedHome").click()
        expect(get("qsEa")).to_have_value("4")
        expect(get("qsTare")).to_have_value("0.250")
        expect(page.locator('[data-qs-tare-unit="KG"]')).to_have_attribute("aria-pressed","true")
        get("qsSavedOrders").get_by_role("button",name="Abrir" if es else "Open").click()
        expect(get("qsEa")).to_have_value("3")
        expect(get("qsTare")).to_have_value("0.250")
        expect(get("qsTotalKg")).not_to_have_text("—")
        for key in (SAVED,ORDERS,SETTINGS,HISTORY,BRAIN,DISMISS):
            assert snapshot()[key]==before[key],key
        assert not errors, errors
        print(f"PASS PRODUCTION v2.6 -> v2.7: {lang}, five saved orders, Quick Seed draft/order, KG tare, preferences, settings, history, records, cache and offline",flush=True)

if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--baseline",type=Path,help="Exact deployed v2.6 Release 1 source; default git archive of its commit")
    args=parser.parse_args()
    with TemporaryDirectory() as temp:
        temp=Path(temp)
        baseline=args.baseline
        if baseline is None:
            baseline=temp/"v26"
            payload=run(["git","archive",BASELINE],cwd=ROOT,check=True,capture_output=True).stdout
            with tarfile.open(fileobj=io.BytesIO(payload)) as artifact:
                artifact.extractall(baseline,filter="data")
        assert json.loads((baseline/"version.json").read_text())["build"]=="v2.6-release-1"
        cert,key=temp/"cert",temp/"key"
        run(["openssl","req","-x509","-nodes","-newkey","rsa:2048","-days","1","-subj","/CN=localhost","-keyout",str(key),"-out",str(cert)],check=True,capture_output=True)
        tls=SSLContext(PROTOCOL_TLS_SERVER);tls.load_cert_chain(cert,key)
        state={"root":baseline,"offline":False}
        handler=suite["Quiet"];handler.state=state
        with ThreadingHTTPServer(("127.0.0.1",0),handler) as server:
            server.socket=tls.wrap_socket(server.socket,server_side=True)
            Thread(target=server.serve_forever,daemon=True).start()
            url=f"https://127.0.0.1:{server.server_port}/"
            try:
                with sync_playwright() as pw, pw.chromium.launch(channel="chromium",args=["--ignore-certificate-errors"]) as browser:
                    print(f"Migration browser: Playwright-managed Chromium {browser.version}",flush=True)
                    for lang in ("en","es"):verify(browser,url,state,baseline,lang)
            finally:
                server.shutdown()
