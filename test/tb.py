"""Client Marionette minimo per provare l'estensione in un Thunderbird separato da quello vero."""
import base64, json, os, socket, subprocess, time

# TB_APP=".../Thunderbird Beta.app" per provare una versione diversa da quella installata.
TB = os.environ.get("TB_APP", "/Applications/Thunderbird.app") + "/Contents/MacOS/thunderbird"

class TB_:
    def __init__(self, profile, port=2899):
        assert "Library/Thunderbird" not in os.path.realpath(profile), "mai il profilo vero"
        self.profile, self.port = profile, port
        os.makedirs(profile, exist_ok=True)
        with open(f"{profile}/user.js", "w") as f:
            for k, v in {"marionette.port": port, "mail.shell.checkDefaultClient": False, "mail.provider.suppress_dialog_on_startup": True,
                         "app.update.enabled": False, "mailnews.start_page.enabled": False, "mail.rights.version": 1, "datareporting.policy.dataSubmissionEnabled": False,
                         "mail.spotlight.enable": False, "toolkit.telemetry.enabled": False, "extensions.autoDisableScopes": 0,
                         "browser.dom.window.dump.enabled": True, "network.proxy.type": 1, "network.proxy.socks": "127.0.0.1", "network.proxy.socks_port": 9, "network.proxy.no_proxies_on": "127.0.0.1",
                         "signon.rememberSignons": True}.items():
                f.write(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n")
        self.log = open(f"{profile}/out.log", "a")
        self.p = subprocess.Popen([TB, "--profile", profile, "--no-remote", "--marionette"], env={**os.environ, "MOZ_REMOTE_ALLOW_SYSTEM_ACCESS": "1"}, stdout=self.log, stderr=self.log)
        self.id = 0; self.buf = b""; t0 = time.time()
        try: self._start(port)
        except BaseException: self.p.kill(); raise
        print(f"      avvio {time.time()-t0:.1f}s", flush=True)

    def _start(self, port):
        for _ in range(150):
            try:
                self.s = socket.create_connection(("127.0.0.1", port), 1); self.s.settimeout(40); self._read(); break
            except OSError:
                if self.p.poll() is not None: raise SystemExit("Thunderbird si e' chiuso")
                time.sleep(.2)
        self.cmd("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {"unhandledPromptBehavior": "ignore"}}})
        self.cmd("Marionette:SetContext", {"value": "chrome"})

    def _read(self):
        while b":" not in self.buf: self._more()
        n, self.buf = self.buf.split(b":", 1); n = int(n)
        while len(self.buf) < n: self._more()
        out, self.buf = self.buf[:n], self.buf[n:]
        return json.loads(out)
    def _more(self):
        d = self.s.recv(65536)
        if not d: raise OSError("chiuso")
        self.buf += d
    def cmd(self, name, args=None):
        self.id += 1
        m = json.dumps([0, self.id, name, args or {}]).encode()
        self.s.sendall(str(len(m)).encode() + b":" + m)
        while True:
            r = self._read()
            if r[0] == 1 and r[1] == self.id: break
        if r[2]: raise RuntimeError(f"{r[2]['error']}: {r[2]['message']}\n{r[2].get('stacktrace','')[:600]}")
        return r[3]
    def js(self, body, *args):
        """Corpo asincrono: puo' usare await e return. w3 = finestra about:3pane corrente."""
        pre = """const cb=arguments[arguments.length-1],A=[...arguments].slice(0,-1);(async()=>{
const {MailServices}=ChromeUtils.importESModule("resource:///modules/MailServices.sys.mjs");
const top_=Services.wm.getMostRecentWindow("mail:3pane");const tabmail=top_.document.getElementById("tabmail");
const w3=tabmail?.currentAbout3Pane;const sleep=ms=>new Promise(r=>top_.setTimeout(r,ms));
const until=async(f,ms=8000)=>{for(let t=0;t<ms;t+=50){let v;try{v=await f()}catch{}if(v)return v;await sleep(50)}throw new Error("tempo scaduto: "+f)};
"""
        r = self.cmd("WebDriver:ExecuteAsyncScript", {"script": pre + body + "\n})().then(v=>cb({v}),e=>cb({e:String(e)+' '+(e.stack||'')}))", "args": list(args), "newSandbox": True, "scriptTimeout": 30000})["value"]
        if "e" in r: raise RuntimeError(r["e"])
        return r.get("v")
    def shot(self, path):
        with open(path, "wb") as f: f.write(base64.b64decode(self.cmd("WebDriver:TakeScreenshot", {"full": True, "hash": False})["value"]))
    def install(self, xpi): return self.cmd("Addon:Install", {"path": xpi, "temporary": False})
    def quit(self):
        try: self.cmd("Marionette:Quit", {"flags": ["eAttemptQuit"]})
        except OSError: pass
        t0 = time.time()
        try: self.p.wait(25); print(f"      chiusura {time.time()-t0:.1f}s", flush=True)
        except subprocess.TimeoutExpired: self.p.kill(); print("ATTENZIONE: chiusura forzata")

    def errors(self):
        """Errori della console che riguardano l'estensione, piu' il suo stato."""
        return self.js("""const {AddonManager}=ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");
const a=await AddonManager.getAddonByID("barra-due-pannelli@dm.net");
const st=Cc["@mozilla.org/consoleAPI-storage;1"].getService(Ci.nsIConsoleAPIStorage).getEvents().filter(e=>e.level=="error"||e.level=="warn").map(e=>e.level+": "+e.arguments.map(x=>x?.stack?x+" "+x.stack.slice(0,500):String(x)).join(" "));
const c=Services.console.getMessageArray().map(m=>{try{m.QueryInterface(Ci.nsIScriptError);return m.flags&1?"":m.errorMessage+" @"+m.sourceName+":"+m.lineNumber}catch{return ""}}).filter(x=>/due-?pannelli|barra|experiment|api\\/|manifest/i.test(x));
return {addon:a&&{active:a.isActive,disabled:a.userDisabled,app:a.appDisabled,v:a.version},errori:[...st,...c].slice(-12)}""")
