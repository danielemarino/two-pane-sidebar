"""Prove con account IMAP veri su un Dovecot locale (Docker), due con le cartelle disposte come Gmail in italiano.
python3 test/imap.py <cartella di lavoro>. Non e' Gmail: ne imita struttura delle cartelle e doppioni in "Tutti i messaggi"."""
import imaplib, json, os, shutil, socket, subprocess, sys, threading, time
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(__file__))
from tb import TB_
here = os.path.dirname(os.path.abspath(__file__)); work = os.path.abspath(sys.argv[1])
NAME, PORT, IMG = "duepannelli-prova-imap", 14143, "dovecot/dovecot:2.4.5"
CONF = """ssl = no
auth_allow_cleartext = yes
mail_max_userip_connections = 100
namespace inbox {
  inbox = yes
  separator = /
%s}
"""
GM = {"[Gmail]/Tutti i messaggi": "\\All", "[Gmail]/Posta inviata": "\\Sent", "[Gmail]/Bozze": "\\Drafts", "[Gmail]/Spam": "\\Junk", "[Gmail]/Cestino": "\\Trash", "[Gmail]/Speciali": "\\Flagged"}
IM = {"Sent": "\\Sent", "Drafts": "\\Drafts", "Trash": "\\Trash", "Junk": "\\Junk", "Archive": "\\Archive"}
USERS = {"gmail1": (GM, ["Viaggi", "Viaggi/Roma"]), "gmail2": (GM, ["Fatture"]), "lavoro": (IM, ["Clienti", "INBOX/Avvisi"]), "altro": (IM, ["Estraneo"])}
bad = 0
def ok(name, v, info=""):
    global bad
    bad += not v; print(("OK      " if v else "FALLITO ") + name, "" if v else info, flush=True)

def msg(i, subj=None):
    return f"Message-ID: <{i}@example.invalid>\r\nDate: Thu, 25 Dec 2026 10:00:00 +0100\r\nFrom: {i} <m@example.invalid>\r\nTo: x@example.invalid\r\nSubject: {subj or i}\r\n\r\nTesto {i}\r\n".encode()
def conn(u):
    c = imaplib.IMAP4("127.0.0.1", PORT, timeout=4); c.login(u, "pass"); return c
def put(u, box, *ids):
    c = conn(u)
    for i in ids: assert c.append(f'"{box}"', None, None, msg(i))[0] == "OK"
    c.logout()
def server():
    """Contenuto del server: {utente/cartella: [Message-ID]}, senza i messaggi marcati come eliminati."""
    out = {}
    for u in USERS:
        c = conn(u)
        for l in c.list()[1]:
            if b"\\Noselect" in l or b"\\NonExistent" in l: continue
            box = l.decode().split(' "/" ')[1].strip('"')
            c.select(f'"{box}"', readonly=True); found = []
            nums = c.search(None, "UNDELETED")[1][0].split()
            if nums:
                for part in c.fetch(b",".join(nums), "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")[1]:
                    if isinstance(part, tuple): found.append(part[1].decode().split("<")[1].split("@")[0])
            out[f"{u}/{box}"] = sorted(found)
        c.logout()
    return out

def finto_gmail(port):
    """Filtro davanti a Dovecot: si annuncia come Gmail e toglie dalle richieste i campi che solo Gmail conosce."""
    ls = socket.create_server(("127.0.0.1", port))
    def pipe(a, b, fix):
        try:
            f = a.makefile("rb")
            while line := f.readline(): b.sendall(fix(line))
        except OSError: pass
        for x in (a, b):
            try: x.shutdown(socket.SHUT_RDWR)
            except OSError: pass
    down = lambda l: l.replace(b" COMPRESS=DEFLATE", b"").replace(b"CAPABILITY IMAP4rev1", b"CAPABILITY IMAP4rev1 X-GM-EXT-1", 1)
    up = lambda l: l.replace(b" X-GM-MSGID X-GM-THRID X-GM-LABELS", b"")
    def accept():
        while True:
            c = ls.accept()[0]; d = socket.create_connection(("127.0.0.1", PORT))
            threading.Thread(target=pipe, args=(c, d, up), daemon=True).start(); threading.Thread(target=pipe, args=(d, c, down), daemon=True).start()
    threading.Thread(target=accept, daemon=True).start()

PRE = """
const F=Ci.nsMsgFolderFlags,K=A[0];await until(()=>w3?.document.getElementById('dpList')?.children.length);
const acc=u=>MailServices.accounts.getAccount(K[u]).incomingServer;const inbox=u=>acc(u).rootFolder.getFolderWithFlags(F.Inbox);
const pick=n=>[...w3.document.querySelectorAll('#dpList li')].find(x=>x.querySelector('.dp-name').textContent==n).querySelector('.dp-name').click();
const badge=n=>[...w3.document.querySelectorAll('#dpList li')].find(x=>x.querySelector('.dp-name').textContent==n)?.querySelector('.dp-badge')?.textContent;
const ids=()=>{const o=[];for(let i=0;i<w3.gDBView.rowCount;i++)o.push(w3.gDBView.getMsgHdrAt(i).messageId.split('@')[0]);return o.sort()};
const {PromiseTestUtils:_}={};const upd=(f)=>new Promise(r=>{const l={onFolderEvent(x,e){if(x==f&&e=='FolderLoaded'){MailServices.mailSession.RemoveFolderListener(l);r()}}};MailServices.mailSession.AddFolderListener(l,Ci.nsIFolderListener.event);f.updateFolder(top_.msgWindow);top_.setTimeout(r,4000)});
const box=(u,p)=>p.split('/').reduce((f,n)=>f.getChildNamed(n),acc(u).rootFolder);
const drag=async(names,target)=>{const hs=[];for(let i=0;i<w3.gDBView.rowCount;i++){const h=w3.gDBView.getMsgHdrAt(i);if(names.includes(h.messageId.split('@')[0]))hs.push(h)}hs.sort((a,b)=>names.indexOf(a.messageId.split('@')[0])-names.indexOf(b.messageId.split('@')[0]));const uris=hs.map(h=>h.folder.getUriForMsg(h));const li=w3.document.createElement('li');li.uri=target.URI;
await w3.folderPane._onDrop({target:li,clientY:0,preventDefault(){},stopPropagation(){},dataTransfer:{dropEffect:'move',mozItemCount:uris.length,mozTypesAt:()=>['text/x-moz-message'],mozGetDataAt:(t,i)=>uris[i]}});await sleep(3000);return uris};
"""
def run(t):
    keys = t.js("""const K={};for(const [u,n] of [['gmail1','Gmail Uno'],['gmail2','Gmail Due'],['lavoro','Lavoro'],['altro','Altro']]){
const li=Cc['@mozilla.org/login-manager/loginInfo;1'].createInstance(Ci.nsILoginInfo);li.init('imap://127.0.0.1',null,'imap://127.0.0.1',u,'pass','','');await Services.logins.addLoginAsync(li);
const s=MailServices.accounts.createIncomingServer(u,'127.0.0.1','imap');s.port=A[0]+(u.startsWith('gmail')?1:0);s.socketType=0;s.authMethod=3;s.prettyName=n;s.loginAtStartUp=true;s.doBiff=true;
const id=MailServices.accounts.createIdentity();id.email=u+'@example.invalid';const a=MailServices.accounts.createAccount();a.incomingServer=s;a.addIdentity(id);K[u]=a.key}
MailServices.accounts.saveAccountInfo();
Services.prefs.setStringPref('extensions.duepannelli.state',JSON.stringify({groups:[{id:'g1',name:'Personale',open:true,accounts:[K.gmail1,K.gmail2,K.lavoro]}],sel:'g1',uri:null}));return K""", PORT)
    t.install(f"{work}/barra-imap.xpi")
    r = t.js(PRE + """for(const u in K){acc(u).QueryInterface(Ci.nsIImapIncomingServer);acc(u).performExpand(top_.msgWindow)}
const want={gmail1:10,gmail2:9,lavoro:8,altro:7};await until(()=>Object.keys(K).every(u=>acc(u).rootFolder.descendants.length>=want[u]),20000).catch(()=>{});
for(const u in K)for(const f of acc(u).rootFolder.descendants)if(!(f.flags&F.ImapNoselect))await upd(f);await sleep(500);
return Object.fromEntries(Object.keys(K).map(u=>[u,{gm:acc(u).QueryInterface(Ci.nsIImapIncomingServer).isGMailServer,f:acc(u).rootFolder.descendants.map(f=>[f.URI.split('127.0.0.1')[1],f.name,(f.flags>>>0).toString(16),f.getTotalMessages(false),f.QueryInterface(Ci.nsIMsgImapMailFolder).isGmailFolder])}]))""", keys)
    ok("riconosciuti come Gmail solo i due account Gmail", [u for u in r if r[u]["gm"]] == ["gmail1", "gmail2"] and sum(f[4] for x in r.values() for f in x["f"]) == 2, r)
    for u, x in r.items():
        print("       ", u, "gmail" if x["gm"] else "")
        for f in x["f"]: print("          ", f)
    r = t.js(PRE + """pick('Personale');await sleep(1500);const tree=[...w3.folderPane._modes.duepannelli.containerList.querySelectorAll('li')];
const count={};for(const row of tree){const f=MailServices.folderLookup.getFolderForURL(row.uri);if(f.isServer)continue;if(f.server.hidden){for(const s of row.dpSources)count[s.URI]=(count[s.URI]??0)+1}else count[row.uri]=(count[row.uri]??0)+1}
const miss=[],twice=[];for(const u of ['gmail1','gmail2','lavoro'])for(const f of acc(u).rootFolder.descendants){if(f.QueryInterface(Ci.nsIMsgImapMailFolder).isGmailFolder||f.flags&F.ImapNoselect)continue;const n=count[f.URI]??0;if(!n)miss.push(f.URI);if(n>1)twice.push(f.URI)}
return {names:tree.map(x=>x.name+(x.dpSources&&!x.dataset.serverType?' <- '+x.dpSources.map(s=>s.server.prettyName+':'+s.name).join(', '):'')),miss,twice,gm:tree.filter(x=>/^\\[Gmail\\]$/.test(x.name)).length,foreign:Object.keys(count).filter(x=>x.includes('altro@')),ids:ids(),sel:w3.gFolder.URI,n:w3.folderTree.selectedRow.unreadCount}""", keys)
    print("        " + "\n        ".join(r["names"]))
    ok("ogni cartella compare una volta sola, [Gmail] nascosta", not r["miss"] and not r["twice"] and not r["gm"] and not r["foreign"], {k: r[k] for k in ("miss", "twice", "gm", "foreign")})
    ok("Inbox di gruppo su IMAP: messaggi dei tre account", r["ids"] == sorted(["g1a", "g1b", "g1c", "g2a", "g2b", "g2c", "la", "lb", "lc"]) and r["n"] == 9, r)
    t.shot(f"{work}/imap.png")
    r = t.js(PRE + """const all=box('gmail2','[Gmail]').getFolderWithFlags(F.Archive);const t0=Date.now(),n0=all.getTotalMessages(false);
const row=[...w3.folderPane._modes.duepannelli.containerList.children].find(x=>x.dpSources?.includes(all));w3.folderTree.updateSelection(row);
await until(()=>w3.gFolder?.URI==row.uri&&w3.gDBView?.rowCount==8,12000).catch(()=>{});const first=[ids().length,all.getTotalMessages(false),Date.now()-t0];
const out={n0,first,dopo:[ids(),all.getTotalMessages(false)]};pick('Personale');await until(()=>w3.gDBView?.rowCount==9);return out""", keys)
    print("        archivi:", r)
    ok("Archivi di gruppo: messaggi di entrambi i Gmail", r["dopo"][0] == sorted([p + x for p in ("g1", "g2") for x in ("a", "b", "c", "vecchio")]), r)
    burst = [f"n{i}" for i in range(15)]; put("gmail1", "INBOX", *burst); put("altro", "INBOX", "estraneo")
    r = t.js(PRE + "await Promise.all(Object.keys(K).map(u=>upd(inbox(u))));await sleep(1500);return {ids:ids(),n:w3.folderTree.selectedRow.unreadCount,b:badge('Gmail Uno')}", keys)
    ok("15 messaggi arrivati insieme con Inbox di gruppo aperta", len(r["ids"]) == 24 and "estraneo" not in r["ids"] and r["n"] == 24 and r["b"] == "18", r)
    b4 = server()
    r = t.js(PRE + "return await drag(['g1a','lc','g2b'],box('lavoro','Clienti'))", keys)
    a = server(); exp = {k: list(v) for k, v in b4.items()}
    for k, i in (("gmail1/INBOX", "g1a"), ("gmail2/INBOX", "g2b"), ("lavoro/INBOX", "lc")): exp[k].remove(i)
    exp["lavoro/Clienti"] = sorted(exp["lavoro/Clienti"] + ["g1a", "g2b", "lc"])
    diff = {k: (exp.get(k), a.get(k)) for k in {*exp, *a} if exp.get(k) != a.get(k)}
    ok("trascinati 3 messaggi di 3 account: verificato sul server", not diff, {"uri": r, "atteso/trovato": diff})
    final = server()
    t.quit(); t.__init__(t.profile, t.port)
    r = t.js(PRE + "await sleep(2500);return {sel:w3.gFolder?.URI,n:ids().length}", keys)
    ok("riavvio con IMAP: gruppo ancora aperto", "due-pannelli" in (r["sel"] or "") and r["n"] == sum(len(final[f"{u}/INBOX"]) for u in ("gmail1", "gmail2", "lavoro")), r)
    print("console:", json.dumps(t.errors()["errori"], indent=1, ensure_ascii=False)[:2500])
    t.js(PRE + 'const {AddonManager}=ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");await (await AddonManager.getAddonByID("barra-due-pannelli@dm.net")).uninstall();await sleep(1500)', keys)
    ok("disinstallata: server identico", server() == final)

os.makedirs(f"{work}/conf.d", exist_ok=True); shutil.rmtree(f"{work}/imap", ignore_errors=True)
boxes = "".join(f'  mailbox "{b}" {{\n    special_use = "{f.replace(chr(92), chr(92)*2)}"\n  }}\n' for m in (GM, IM) for b, f in m.items())
open(f"{work}/conf.d/prova.conf", "w").write(CONF % boxes)
if os.path.exists(f"{work}/barra-imap.xpi"): os.remove(f"{work}/barra-imap.xpi")
subprocess.run(["zip", "-qr", f"{work}/barra-imap.xpi", ".", "-x", ".*"], cwd=f"{here}/../estensione", check=True)
cid = subprocess.run(["docker", "run", "-d", "--rm", "--name", NAME, "-p", f"127.0.0.1:{PORT}:31143", "-v", f"{work}/conf.d/prova.conf:/etc/dovecot/conf.d/mail.conf:ro", "-e", "USER_PASSWORD={PLAIN}pass", IMG], check=True, capture_output=True, text=True).stdout.strip()
try:
    for i in range(70):
        try: conn("gmail1").logout(); break
        except Exception as e: err = e; time.sleep(.3)
    else: raise SystemExit(f"Dovecot non risponde: {err}\n" + subprocess.run(["docker", "logs", cid], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True).stdout[-1500:])
    for u, (special, own) in USERS.items():
        c = conn(u)
        for b in [*special, *own]:
            r = c.create(f'"{b}"'); assert r[0] == "OK", (b, r); c.subscribe(f'"{b}"')
        c.subscribe("INBOX"); c.logout()
    for u, p in (("gmail1", "g1"), ("gmail2", "g2"), ("lavoro", "l"), ("altro", "x")):
        put(u, "INBOX", *[p + x for x in "abc"])
        if u.startswith("gmail"): put(u, "[Gmail]/Tutti i messaggi", *[p + x for x in "abc"], p + "vecchio")
    finto_gmail(PORT + 1)
    t = TB_(f"{work}/imap", 2920)
    try: run(t)
    except Exception as e:
        bad += 1; print("INTERROTTO", str(e)[:900])
        try: print("console:", json.dumps(t.errors()["errori"], indent=1)[:2000]); t.shot(f"{work}/imap-errore.png")
        except Exception: pass
    finally: t.quit()
finally:
    subprocess.run(["docker", "stop", "-t", "2", cid], capture_output=True)
sys.exit(bool(bad))
