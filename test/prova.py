"""Prove dell'estensione in Thunderbird separati, con account finti.
python3 prova.py <cartella di lavoro>: prepara un profilo e lancia gli scenari in parallelo su copie."""
import json, os, re, shutil, subprocess, sys, time, zipfile
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(__file__))
from tb import TB_
here = os.path.dirname(os.path.abspath(__file__)); work = os.path.abspath(sys.argv[1])
base = f"{work}/base"; xpi = f"{work}/barra.xpi"
SETUP = """
const F=Ci.nsMsgFolderFlags,out={};
for(const [user,name,boxes] of [["studio","Studio Verdi",["Preventivi","Clienti"]],["casa","Casa",["Bollette"]],["foto","Fotografia",["Concorsi"]]]){
 const s=MailServices.accounts.createIncomingServer(user,user+".invalid","pop3");s.prettyName=name;s.loginAtStartUp=false;s.doBiff=false;
 const id=MailServices.accounts.createIdentity();id.email=user+"@example.invalid";id.fullName=name;
 const a=MailServices.accounts.createAccount();a.incomingServer=s;a.addIdentity(id);
 const root=s.rootFolder.QueryInterface(Ci.nsIMsgLocalMailFolder);
 const mk=(n,f)=>{let x=root.getFolderWithFlags(f||0x7fffffff);if(!x||!f){x=root.createLocalSubfolder(n)}if(f)x.setFlag(f);return x.QueryInterface(Ci.nsIMsgLocalMailFolder)};
 const inbox=mk("Inbox",F.Inbox);mk("Sent",F.SentMail);mk("Drafts",F.Drafts);mk("Trash",F.Trash);for(const b of boxes)mk(b);
 for(let i=1;i<=2;i++)inbox.addMessage("Message-ID: <"+user+i+"@example.invalid>\\r\\nDate: Thu, 25 Dec 2026 10:0"+i+":00 +0100\\r\\nFrom: "+name+" "+i+" <m@example.invalid>\\r\\nTo: x@example.invalid\\r\\nSubject: "+name+" messaggio "+i+"\\r\\n\\r\\nTesto\\r\\n");
 out[user]=a.key}
if(!MailServices.accounts.accounts.some(a=>a.incomingServer?.type=="none"))MailServices.accounts.createLocalMailAccount();
MailServices.accounts.saveAccountInfo();return out;"""
ROWS = "const rows=()=>[...w3.folderTree.querySelectorAll('li:not(.unselectable)')].map(r=>r.name);const pick=n=>{const l=[...w3.document.querySelectorAll('#dpList li')].find(x=>x.querySelector('.dp-name').textContent==n);l.querySelector('.dp-name').click()};const badge=n=>[...w3.document.querySelectorAll('#dpList li')].find(x=>x.querySelector('.dp-name').textContent==n)?.querySelector('.dp-badge')?.textContent;const row=n=>[...w3.folderTree.querySelectorAll('li')].find(r=>r.name==n);const STATE='extensions.duepannelli.state';"
READY = ROWS + "await until(()=>w3?.document.getElementById('dpList')?.children.length);await sleep(300);const from=()=>{const o=[];for(let i=0;i<w3.gDBView.rowCount;i++)o.push(w3.gDBView.getMsgHdrAt(i).folder.server.prettyName);return o.sort()};const F=Ci.nsMsgFolderFlags;const acc=k=>MailServices.accounts.getAccount(k).incomingServer.rootFolder;const inbox=k=>acc(k).getFolderWithFlags(F.Inbox).QueryInterface(Ci.nsIMsgLocalMailFolder);const add=(k,n)=>inbox(k).addMessage('Message-ID: <new'+n+'@example.invalid>\\r\\nDate: Thu, 25 Dec 2026 11:00:00 +0100\\r\\nFrom: a@example.invalid\\r\\nSubject: Nuovo '+n+'\\r\\n\\r\\nx\\r\\n');const list=()=>[...w3.document.querySelectorAll('#dpList .dp-name')].map(x=>x.textContent);const menu=async(n,label)=>{const li=[...w3.document.querySelectorAll('#dpList li')].find(x=>x.querySelector('.dp-name').textContent==n);li.dispatchEvent(new w3.MouseEvent('contextmenu',{bubbles:true,cancelable:true}));const p=w3.document.getElementById('dpContext');const items=[...p.children].map(m=>m.getAttribute('label'));if(label)[...p.children].find(m=>m.getAttribute('label')?.includes(label)).doCommand();p.hidePopup();return items};"
AM = 'const {AddonManager}=ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");const ad=await AddonManager.getAddonByID("barra-due-pannelli@dm.net");'
bad = 0
def ok(name, v, info=""):
    global bad
    bad += not v; print(("OK      " if v else "FALLITO ") + name, info if not v else "", flush=True)

def gruppo(t, k):
    r = t.js(READY + "pick('Studio Verdi');await sleep(300);return {rows:rows(),sel:w3.gFolder?.URI,cls:w3.folderTree.selectedRow?.classList.contains('selected'),b:badge('Studio Verdi'),n:w3.gDBView?.rowCount}")
    ok("solo le cartelle dell'account", "Preventivi" in r["rows"] and "Bollette" not in r["rows"], r)
    ok("Inbox scelta ed evidenziata", (r["sel"] or "").endswith("/Inbox") and r["cls"] and r["n"] == 2 and r["b"] == "2", r)
    r = t.js(READY + "pick('Personale');await until(()=>w3.gFolder?.server.hidden);const before=w3.folderTree.selectedRow.unreadCount;await until(()=>w3.gDBView?.rowCount==4);return {rows:rows(),from:from(),before,srv:row('Casa').unreadCount}")
    ok("Inbox di gruppo: solo i due account", r["from"] == ["Casa", "Casa", "Fotografia", "Fotografia"], r)
    ok("contatore giusto alla prima apertura", r["before"] == 4 and r["srv"] == 0, r)
    print("        cartelle del gruppo:", r["rows"])
    t.shot(f"{work}/gruppo.png")
    r = t.js(READY + "add(A[0],1);add(A[1],2);await sleep(900);return {from:from(),n:w3.folderTree.selectedRow.unreadCount,casa:badge('Casa')}", k["casa"], k["studio"])
    ok("messaggio nuovo: entra nel gruppo, quello di un altro account no", r["from"].count("Casa") == 3 and "Studio Verdi" not in r["from"] and r["n"] == 5 and r["casa"] == "3", r)
    r = t.js(READY + "const it=await menu('Fotografia','Togli da');await sleep(500);pick('Personale');await sleep(700);return {it,from:from(),list:list(),n:w3.folderTree.selectedRow.unreadCount}")
    ok("account tolto dal gruppo: Inbox si restringe", r["from"] == ["Casa"] * 3 and r["n"] == 3, r)
    r = t.js(READY + "await menu('Studio Verdi','Sposta in');await sleep(500);pick('Personale');await sleep(700);return from()")
    ok("account aggiunto al gruppo: Inbox si allarga", r == ["Casa"] * 3 + ["Studio Verdi"] * 3, r)

def navigazione(t, k):
    r = t.js(READY + "pick('Studio Verdi');await sleep(300);w3.displayFolder(inbox(A[0]).URI);await sleep(400);return {f:w3.gFolder.URI,rows:rows(),n:w3.gDBView.rowCount}", k["foto"])
    ok("salto a cartella di un altro account", "Concorsi" in r["rows"] and "foto@" in r["f"] and r["n"] == 2, r)
    r = t.js(READY + "acc(A[0]).QueryInterface(Ci.nsIMsgLocalMailFolder).createLocalSubfolder('Nuova');await sleep(500);const tops=()=>[...w3.folderPane._modes.duepannelli.containerList.children].map(r=>r.name);const a=tops(),f1=w3.gFolder.URI;acc(A[0]).getChildNamed('Nuova').deleteSelf(null);await sleep(500);return {a,b:tops(),same:f1==w3.gFolder.URI}", k["foto"])
    ok("cartella creata ed eliminata: elenco aggiornato, selezione ferma", "Nuova" in r["a"] and "Nuova" not in r["b"] and r["same"], r)
    r = t.js(READY + "tabmail.openTab('mail3PaneTab',{folderURI:inbox(A[0]).URI});const w=await until(()=>{const x=tabmail.currentAbout3Pane;return x!=w3&&x?.document.getElementById('dpList')?.children.length&&x});await sleep(400);const f=w.gFolder?.URI;tabmail.closeTab(tabmail.currentTabInfo);return {f}", k["casa"])
    ok("nuova scheda di posta agganciata sulla cartella richiesta", "casa@" in (r["f"] or ""), r)
    r = t.js(READY + """const out=[];for(let i=0;i<12;i++){const key=A[i%2],w0=tabmail.currentAbout3Pane;tabmail.openTab('mail3PaneTab',{folderURI:inbox(key).URI});const w=await until(()=>{const x=tabmail.currentAbout3Pane;return x!=w0&&x?.document.getElementById('dpList')?.children.length&&x});await sleep(150);out.push(w.gFolder?.URI==inbox(key).URI);tabmail.closeTab(tabmail.currentTabInfo)}return out""", k["casa"], k["studio"])
    ok("12 nuove schede di fila, ognuna sulla sua cartella", all(r), r)
    # Rallenta apposta l'avvio della scheda tra la riga scelta nell'elenco e l'apertura della cartella.
    r = t.js(READY + """const w0=w3;let slowed=false;const tab=tabmail.openTab('mail3PaneTab',{folderURI:inbox(A[0]).URI});tab.chromeBrowser.addEventListener('DOMContentLoaded',()=>{const x=tab.chromeBrowser.contentWindow;if(!x.threadPane)return;const old=x.setTimeout.bind(x);x.setTimeout=(f,ms,...a)=>{if(ms===undefined){slowed=true;ms=700}return old(f,ms,...a)}},{capture:true});
const w=await until(()=>{const x=tab.chromeBrowser.contentWindow;return slowed&&x?.document.getElementById('dpList')?.children.length&&x});await sleep(1200);const out={slowed,f:w.gFolder?.URI,sel:w.folderTree.selectedRow?.uri};tabmail.closeTab(tab);return out""", k["casa"])
    ok("scheda lenta a partire: cartella giusta lo stesso", r["slowed"] and "casa@" in (r["f"] or "") and "casa@" in (r["sel"] or ""), r)
    r = t.js(READY + "pick('Personale');await until(()=>w3.gFolder?.server.hidden);const real=inbox(A[0]).getTotalMessages(false);await menu('Personale','Elimina');await sleep(800);return {list:list(),f:w3.gFolder?.URI,real:[real,inbox(A[0]).getTotalMessages(false)],left:MailServices.accounts.findServer('nobody','due-pannelli.invalid','none')?.rootFolder.subFolders.length}", k["casa"])
    ok("gruppo eliminato: account e messaggi restano", "Personale" not in r["list"] and "Casa" in r["list"] and r["real"] == [2, 2] and r["left"] == 0, r)
    t.quit(); t.__init__(t.profile, t.port)
    r = t.js(READY + "return {l:list(),f:w3.gFolder?.URI}")
    ok("riavvio: stato conservato", "Personale" not in r["l"] and r["f"], r)

def rimozione(t, k):
    t.js(READY + "pick('Personale');await until(()=>w3.gFolder?.server.hidden)")
    r = t.js(READY + AM + "await ad.disable();await sleep(900);const d={box:!!w3.document.getElementById('dpAccounts'),modes:w3.folderPane.activeModes,rows:rows(),store:Services.xulStore.getValue('chrome://messenger/content/messenger.xhtml','folderTree','mode')};await ad.enable();await until(()=>w3.document.getElementById('dpList')?.children.length);d.back=list();return d")
    ok("disattivata: torna la barra di serie", not r["box"] and r["modes"] == ["all"] and "Studio Verdi" in r["rows"] and "Casa" in r["rows"] and "duepannelli" not in r["store"], r)
    ok("riattivata: gruppi ancora li'", "Personale" in r["back"], r)
    r = t.js(READY + AM + "await ad.uninstall();await sleep(1200);return {box:!!w3.document.getElementById('dpAccounts'),modes:w3.folderPane.activeModes,rows:rows(),srv:!!MailServices.accounts.findServer('nobody','due-pannelli.invalid','none'),pref:Services.prefs.prefHasUserValue('extensions.duepannelli.state'),msg:A.map(x=>inbox(x).getTotalMessages(false))}", *k.values())
    ok("disinstallata: nessuna traccia, posta intatta", not r["box"] and r["modes"] == ["all"] and not r["srv"] and not r["pref"] and r["msg"] == [2, 2, 2], r)

def sposta(t, k):
    """Trascina insieme messaggi di due account dalla Inbox di gruppo, passando dal gestore vero di Thunderbird."""
    pre = READY + """const ids=f=>[...f.messages].map(h=>h.messageId.split('@')[0]).sort();const all=()=>Object.fromEntries(['casa','foto','studio'].flatMap((n,i)=>[[n,ids(inbox(A[i]))],[n+'/dest',ids(acc(A[i]).getChildNamed({casa:'Bollette',foto:'Concorsi',studio:'Clienti'}[n]))]]));
const drag=async(names,key,box,effect='move')=>{const hs=[];for(let i=0;i<w3.gDBView.rowCount;i++){const h=w3.gDBView.getMsgHdrAt(i);if(names.includes(h.messageId.split('@')[0]))hs.push(h)}hs.sort((a,b)=>names.indexOf(a.messageId.split('@')[0])-names.indexOf(b.messageId.split('@')[0]));const uris=hs.map(h=>h.folder.getUriForMsg(h));const li=w3.document.createElement('li');li.uri=acc(key).getChildNamed(box).URI;
await w3.folderPane._onDrop({target:li,clientY:0,preventDefault(){},stopPropagation(){},dataTransfer:{dropEffect:effect,mozItemCount:uris.length,mozTypesAt:()=>['text/x-moz-message'],mozGetDataAt:(t,i)=>uris[i]}});await sleep(1500);return uris};
"""
    ks = [k["casa"], k["foto"], k["studio"]]
    t.js(READY + "add(A[0],'c3');add(A[1],'f3');pick('Personale');await until(()=>w3.gDBView?.rowCount==6)", *ks)
    start = t.js(pre + "return all()", *ks)
    r = t.js(pre + "const u=await drag(['casa1','newf3'],A[0],'Bollette');return {u,...all()}", *ks)
    ok("trascinati 2 messaggi di 2 account verso il primo", r["casa/dest"] == ["casa1", "newf3"] and r["casa"] == ["casa2", "newc3"] and r["foto"] == ["foto1", "foto2"], r)
    r = t.js(pre + "const u=await drag(['foto1','casa2'],A[2],'Clienti');return {u,...all()}", *ks)
    ok("trascinati 2 messaggi di 2 account verso un terzo", r["studio/dest"] == ["casa2", "foto1"] and r["casa"] == ["newc3"] and r["foto"] == ["foto2"], r)
    r = t.js(pre + "const u=await drag(['newc3','foto2'],A[2],'Clienti','copy');return {u,...all()}", *ks)
    ok("copia: gli originali restano", r["studio/dest"] == ["casa2", "foto1", "foto2", "newc3"] and r["casa"] == ["newc3"] and r["foto"] == ["foto2"], r)
    r = t.js(pre + "const tm=MailServices.txns.transactionManager;for(let i=0;i<12&&tm.numberOfUndoItems;i++){tm.undoTransaction();await sleep(700)}return all()", *ks)
    ok("annulla: tutto torna com'era", r == start, r)

def finestra(t, k):
    """Crea e rinomina un gruppo scrivendo il nome nella finestra di dialogo vera."""
    def dialogo(voce, su, testo, accetta=True):
        t.js(READY + "top_.setTimeout(()=>menu(A[0],A[1]),50)", su, voce)
        for _ in range(40):
            try: t.cmd("WebDriver:SendAlertText", {"text": testo}); break
            except RuntimeError as e:
                if "no such alert" not in str(e): raise
                time.sleep(.1)
        else: raise RuntimeError("la finestra non si e' aperta")
        t.cmd("WebDriver:AcceptAlert" if accetta else "WebDriver:DismissAlert"); time.sleep(.5)
    dialogo("Nuovo gruppo", "Studio Verdi", "Ufficio")
    r = t.js(READY + "pick('Ufficio');await sleep(800);return {l:list(),from:from()}")
    ok("gruppo creato dalla finestra", "Ufficio" in r["l"] and r["from"] == ["Studio Verdi"] * 2, r)
    dialogo("Rinomina", "Ufficio", "Clienti & soci")
    r = t.js(READY + "return {l:list(),f:w3.gFolder.URI,from:from()}")
    ok("gruppo rinominato, vista ferma", "Clienti & soci" in r["l"] and "Ufficio" not in r["l"] and r["from"] == ["Studio Verdi"] * 2, r)
    dialogo("Rinomina", "Clienti & soci", "Sbagliato", False)
    ok("annullando non cambia nulla", "Clienti & soci" in t.js(READY + "return list()"))

DRAG = READY + """
const li=n=>[...w3.document.querySelectorAll('#dpList li')].find(x=>x.querySelector('.dp-name').textContent==n);
const st=()=>JSON.parse(Services.prefs.getStringPref(STATE));const view=()=>[...w3.document.querySelectorAll('#dpList li')].map(x=>(x.classList.contains('dp-kid')?'- ':'')+x.querySelector('.dp-name').textContent);
const ev=(t,n,y,dt)=>n.dispatchEvent(new w3.DragEvent(t,{bubbles:true,cancelable:true,clientX:n.getBoundingClientRect().left+60,clientY:n.getBoundingClientRect().top+n.getBoundingClientRect().height*y,dataTransfer:dt}));
const drag=async(a,b,y,drop=true)=>{const dt=new w3.DataTransfer();const s=li(a),d=b=='FONDO'?w3.document.getElementById('dpFoldersTitle'):li(b);ev('dragstart',s,.5,dt);ev('dragover',d,y,dt);const mark=[...d.classList].filter(c=>/before|after|into|end/.test(c)).join();if(drop)ev('drop',d,y,dt);ev('dragend',s,.5,dt);await sleep(400);return mark};
"""
def riordino(t, k):
    r = t.js(DRAG + "const v0=view(),m=await drag('Studio Verdi','Personale',.1);return {v0,m,v:view()}")
    first = r["v0"].index("Personale") < r["v0"].index("Studio Verdi")
    if not first: r = t.js(DRAG + "const v0=view(),m=await drag('Personale','Studio Verdi',.1);return {v0,m,v:view()}")
    ok("riga spostata prima di un'altra, con la linea", r["m"] == "dp-before" and r["v"] != r["v0"] and sorted(r["v"]) == sorted(r["v0"]), r)
    r = t.js(DRAG + "await drag('Personale','Studio Verdi',.1);const a=view();const m=await drag('Personale','Studio Verdi',.9);return {a,m,b:view()}")
    ok("gruppo spostato intero, prima e dopo", r["a"][:3] == ["Personale", "- Casa", "- Fotografia"] and r["b"].index("Studio Verdi") < r["b"].index("Personale") and r["b"][r["b"].index("Personale"):][:3] == ["Personale", "- Casa", "- Fotografia"], r)
    r = t.js(DRAG + "const m=await drag('Fotografia','Casa',.1);return {m,v:view()}")
    ok("ordine cambiato dentro il gruppo", r["v"][r["v"].index("Personale"):][:3] == ["Personale", "- Fotografia", "- Casa"], r)
    r = t.js(DRAG + "const m=await drag('Studio Verdi','Personale',.5);pick('Personale');await until(()=>w3.gDBView?.rowCount==6);return {m,v:view(),from:[...new Set(from())]}")
    ok("account trascinato nel gruppo: Inbox si allarga", r["m"] == "dp-into" and "- Studio Verdi" in r["v"] and len(r["from"]) == 3, r)
    r = t.js(DRAG + "const m=await drag('Casa','FONDO',.5);await sleep(500);return {m,v:view(),from:[...new Set(from())].sort()}")
    ok("account trascinato fuori, in fondo", r["v"][-1] == "Casa" and r["from"] == ["Fotografia", "Studio Verdi"], r)
    r = t.js(DRAG + "const b=JSON.stringify(st()),v0=view();const m=await drag('Casa','Personale',.5,false);await drag('Personale','Fotografia',.5);await drag('Casa','Casa',.9);return {m,same:b==JSON.stringify(st()),v0,v:view(),marks:w3.document.querySelectorAll('.dp-before,.dp-after,.dp-into,.dp-end,.dp-dragged').length}")
    ok("trascinamento annullato o su se stesso: nulla cambia", r["same"] and r["v"] == r["v0"] and not r["marks"], r)
    r = t.js(DRAG + """const dt=new w3.DataTransfer(),s=li('Casa');ev('dragstart',s,.5,dt);add(A[0],7);await sleep(900);const alive=s.isConnected;ev('dragend',s,.5,dt);await sleep(200);return {alive,b:badge('Casa')}""", k["casa"])
    ok("posta in arrivo durante il trascinamento: riga ferma, poi contatore giusto", r["alive"] and r["b"] == "3", r)
    # Gesto vero del mouse dentro Gecko, senza toccare il puntatore di sistema.
    r = t.js(DRAG + """const ds=Cc['@mozilla.org/widget/dragservice;1'].getService(Ci.nsIDragService);ds.startDragSessionForTests(w3,Ci.nsIDragService.DRAGDROP_ACTION_MOVE);
let got=null;const l=e=>{got=[e.isTrusted,e.target.dataset?.dpId,[...e.dataTransfer.types]]};w3.addEventListener('dragstart',l);
try{const b=li('Casa').getBoundingClientRect(),x=b.left+60,y=b.top+12,u=w3.windowUtils;const send=(t,dx,dy)=>u.sendMouseEvent?u.sendMouseEvent(t,x+dx,y+dy,0,t=='mousemove'?0:1,0):w3.synthesizeMouseEvent(t,x+dx,y+dy,{button:0,clickCount:t=='mousemove'?0:1,buttons:1},{});
send('mousedown',0,0);for(let i=1;i<6;i++){send('mousemove',i*3,-i*6);await sleep(30)}await sleep(200);send('mouseup',15,-30)}finally{w3.removeEventListener('dragstart',l);try{ds.getCurrentSession(w3)?.endDragSession(true,0)}catch{}}await sleep(300);return {got,v:view()}""")
    ok("il gesto del mouse avvia il trascinamento", r["got"] and r["got"][0] and r["got"][1] == k["casa"], r)
    v = t.js(DRAG + "return view()")
    t.shot(f"{work}/riordino.png"); t.quit(); t.__init__(t.profile, t.port)
    ok("riavvio: ordine conservato", t.js(DRAG + "return view()") == v, v)
    r = t.js(DRAG + "await menu('Personale','Elimina');await sleep(600);return view()")
    ok("gruppo eliminato: gli account restano al suo posto", r == [x.removeprefix("- ") for x in v if x != "Personale"], (v, r))

def aggiorna(t, k):
    """Da ogni versione precedente alla versione nuova: gruppi e selezione devono restare."""
    for v in ("0.1.1", "0.2.0", "0.3.0", "0.4.0", "0.5.0", "0.5.1", "0.6.0", "0.7.0", "0.8.0"): da_versione(t, v)

def da_versione(t, v):
    old = f"{here}/pacchetti/barra-due-pannelli-{v}.xpi"
    t.js(READY + AM + "const s=Services.prefs.getStringPref(STATE);await ad.uninstall();await sleep(800);Services.prefs.setStringPref(STATE,s)")
    t.install(old); t.js(READY + "pick('Personale');await until(()=>w3.gDBView?.rowCount==4)")
    t.install(xpi)
    r = t.js("await sleep(1200);" + DRAG + AM + "return {ver:ad.version,v:view(),n:w3.gDBView.rowCount,boxes:w3.document.querySelectorAll('#dpAccounts').length,m:await drag('Fotografia','Casa',.1),v2:view(),foot:w3.document.querySelectorAll('#dpFoot').length}")
    ok(f"aggiornamento da {v}: gruppi intatti, riordino attivo", r["ver"] != v and r["foot"] == 1 and "- Casa" in r["v"] and r["n"] == 4 and r["boxes"] == 1 and r["v2"].index("- Fotografia") < r["v2"].index("- Casa"), r)

def fulmine(t, k):
    pre = DRAG + """const bolt=async()=>{w3.document.querySelector('#dpBolt').click();await sleep(400)};const tree=()=>[...w3.folderPane._modes.duepannelli.containerList.querySelectorAll('li')].map(r=>r.name);
const sub=(key,n)=>acc(key).getChildNamed(n).QueryInterface(Ci.nsIMsgLocalMailFolder);const put=(f,n)=>f.addMessage('Message-ID: <'+n+'@example.invalid>\\r\\nDate: Thu, 25 Dec 2026 11:00:00 +0100\\r\\nFrom: a@example.invalid\\r\\nSubject: '+n+'\\r\\n\\r\\nx\\r\\n');const readAll=f=>f.markAllMessagesRead(null);
"""
    r = t.js(pre + "pick('Casa');await sleep(400);const v0=view(),t0=tree();readAll(inbox(A[1]));await sleep(400);await bolt();return {v0,t0,v:view(),t:tree(),w:w3.document.querySelector('#dpBolt').getBoundingClientRect().width,p:w3.document.querySelector('#dpBolt').getAttribute('aria-pressed'),low:Math.round(w3.document.getElementById('folderPane').getBoundingClientRect().bottom-w3.document.getElementById('dpFoot').getBoundingClientRect().bottom)}", k["casa"], k["foto"])
    ok("acceso: restano solo account e cartelle con non letti", "- Fotografia" not in r["v"] and "Cartelle locali" not in r["v"] and {"Personale", "- Casa", "Studio Verdi"} == set(r["v"]) and len(r["t"]) == 1 and r["p"] == "true" and r["low"] == 0 and r["w"] == 30, r)
    t.shot(f"{work}/fulmine.png")
    r = t.js(pre + "readAll(inbox(A[0]));await sleep(500);const a=[view(),tree(),w3.gFolder.URI==inbox(A[0]).URI,w3.gDBView.rowCount];pick('Studio Verdi');await sleep(500);return {a,v:view(),n:w3.gDBView.rowCount}", k["casa"])
    ok("letto tutto: cartella aperta ferma, sparisce cambiando account", "- Casa" in r["a"][0] and len(r["a"][1]) == 1 and r["a"][2] and r["a"][3] == 2 and r["v"] == ["Studio Verdi"] and r["n"] == 2, r)
    r = t.js(pre + "put(sub(A[0],'Concorsi'),'c1');put(sub(A[1],'Trash'),'t1');await sleep(600);const v=view();pick('Fotografia');await sleep(500);return {v,t:tree(),f:w3.gFolder.name}", k["foto"], k["casa"])
    ok("non letto in una sottocartella: account e cartella compaiono; Cestino ignorato", r["v"] == ["Studio Verdi", "Personale", "- Fotografia"] and r["t"] == ["Concorsi"] and r["f"] == "Concorsi", r)
    r = t.js(pre + "pick('Personale');await sleep(600);const g=tree(),gv=[w3.gFolder.server.hidden||w3.gFolder.name];w3.displayFolder(inbox(A[0]).URI);await sleep(500);const j=[w3.gFolder.URI==inbox(A[0]).URI,tree().length,w3.gDBView.rowCount];pick('Studio Verdi');await sleep(400);return {g,gv,j}", k["casa"])
    ok("gruppo filtrato e salto a una cartella nascosta", r["g"] == ["Fotografia", "Concorsi"] and r["j"] == [True, 1, 2], r)
    r = t.js(pre + "const u=inbox(A[0]).URI;const c=w3.folderPane._modes.duepannelli.containerList;readAll(inbox(A[0]));readAll(sub(A[1],'Concorsi'));await sleep(500);return {v:view(),t:tree(),f:w3.gFolder.URI==u}", k["studio"], k["foto"])
    ok("niente da leggere: resta la voce aperta", r["v"] == ["Studio Verdi"] and len(r["t"]) == 1 and r["f"], r)
    t.quit(); t.__init__(t.profile, t.port)
    r = t.js(pre + "const v=view();await bolt();return {v,dopo:view(),t:tree(),f:w3.gFolder.URI==inbox(A[0]).URI,h:[...w3.document.querySelectorAll('.dp-title')].map(x=>x.textContent)}", k["studio"])
    ok("riavvio: filtro ricordato; spento torna tutto", r["v"] == ["Studio Verdi"] and len(r["dopo"]) == 5 and "Preventivi" in r["t"] and r["f"] and r["h"][:2] == ["Account", "Cartelle"], r)

def icone(t, k):
    pre = DRAG + """const F2={Archivio:F.Archive,Modelli:F.Templates,Spam:F.Junk,Uscita:F.Queue};const look=r=>{const i=r.icon??r.querySelector('.icon'),c=w3.getComputedStyle(i);return {type:r.dataset.folderType??r.dataset.serverType??'',mask:c.maskImage.length,color:c.getPropertyValue('--icon-color').trim(),w:i.getBoundingClientRect().width}};
const rows2=()=>Object.fromEntries([...w3.folderPane._modes.duepannelli.containerList.querySelectorAll('li')].map(r=>[r.name,look(r)]));
"""
    r = t.js(pre + "const root=acc(A[0]).QueryInterface(Ci.nsIMsgLocalMailFolder);for(const n in F2)root.createLocalSubfolder(n).setFlag(F2[n]);pick('Studio Verdi');await sleep(700);return rows2()", k["studio"])
    col = {x["type"]: x["color"] for x in r.values()}
    ok("ogni tipo di cartella ha forma e colore propri", all(x["mask"] > 60 and x["w"] == 16 for x in r.values()) and {"inbox", "archive", "drafts", "templates", "sent", "junk", "trash", "outbox", ""} <= set(col) and "#ff9326" in col["inbox"] and col["trash"] == "#ff5b45", r)
    t.shot(f"{work}/icone-scuro.png")
    r = t.js(pre + """const cr=w3.folderPane.getRowForFolder(acc(A[0]).getChildNamed('Clienti'));cr.setIconColor('#00ff00');const a=look(cr).color;cr.setIconColor('');cr.dataset.isBusy='true';const b=look(cr).mask;delete cr.dataset.isBusy;return {a,b,c:look(cr).color}""", k["studio"])
    ok("colore scelto dall'utente rispettato, icona di attivita' di serie", r["a"] == "#00ff00" and r["b"] <= 6 and r["c"] == "#9aa3ad", r)
    t.js(pre + "Services.prefs.setIntPref('ui.systemUsesDarkTheme',0);Services.prefs.setIntPref('layout.css.prefers-color-scheme.content-override',1);const {AddonManager}=ChromeUtils.importESModule('resource://gre/modules/AddonManager.sys.mjs');await (await AddonManager.getAddonByID('thunderbird-compact-light@mozilla.org')).enable();pick('Personale');await sleep(900)")
    t.shot(f"{work}/icone-chiaro.png")
    r = t.js(pre + AM + "await ad.disable();await sleep(800);return look(w3.folderTree.querySelector('li[data-folder-type=inbox]')).mask")
    ok("disattivata: icone di serie", r <= 6, r)

def ricerca(t, k):
    pre = READY + """const {Gloda}=ChromeUtils.importESModule('resource:///modules/gloda/GlodaPublic.sys.mjs');const {GlodaMsgSearcher}=ChromeUtils.importESModule('resource:///modules/gloda/GlodaMsgSearcher.sys.mjs');
const count=q=>new Promise(r=>{new GlodaMsgSearcher({onItemsAdded(){},onItemsModified(){},onItemsRemoved(){},onQueryCompleted:x=>r(x.items.length)},q).getCollection()});
const field=()=>w3.document.querySelector('#dpSearch input');const type=(q,key='Enter')=>{field().focus();field().value=q;field().dispatchEvent(new w3.KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}))};
const res=async(n)=>{const w=await until(()=>{const x=tabmail.currentTabInfo;const y=x.chromeBrowser?.contentWindow;return x.mode.name=='mail3PaneTab'&&y!=w3&&y.gViewWrapper?.isSynthetic&&y.gDBView&&(n===undefined||y.gDBView.rowCount==n)&&y});await sleep(400);const o=[];for(let i=0;i<w.gDBView.rowCount;i++)o.push(w.gDBView.getMsgHdrAt(i).subject);return {w,s:o.sort(),title:tabmail.currentTabInfo.title,modes:tabmail.tabInfo.map(x=>x.mode.name)}};const back=()=>tabmail.closeTab(tabmail.currentTabInfo);
"""
    t.js(pre + "const {GlodaMsgIndexer}=ChromeUtils.importESModule('resource:///modules/gloda/IndexMsg.sys.mjs');for(const x of MailServices.accounts.allFolders)if(!x.server.hidden&&x.getTotalMessages(false)>0)GlodaMsgIndexer.indexFolder(x,{force:true});await until(async()=>await count('messaggio')==6,25000)")
    r = t.js(pre + "type('messaggio');const {w,...o}=await res(6);const ok=w.threadTree.getBoundingClientRect().height>100;back();return {...o,ok,v:field().value}")
    ok("campo nella barra: subito l'elenco, da tutti gli account", len(r["s"]) == 6 and r["ok"] and set(r["modes"]) == {"mail3PaneTab"} and r["title"] == "messaggio" and r["v"] == "", r)
    r = t.js(pre + "top_.document.querySelector('#unifiedToolbarContent .search-bar global-search-bar').dispatchEvent(new top_.CustomEvent('search',{detail:'Fotografia'}));const {w,...o}=await res(2);w.threadTree.selectedIndex=0;await sleep(800);o.msg=w.messagePane?.messageBrowser?.contentWindow?.gMessage?.subject;return o")
    ok("ricerca in alto: subito l'elenco, il messaggio si apre", r["s"] == ["Fotografia messaggio 1", "Fotografia messaggio 2"] and set(r["modes"]) == {"mail3PaneTab"} and "Fotografia" in (r["msg"] or ""), r)
    t.shot(f"{work}/ricerca.png"); t.js("tabmail.closeTab(tabmail.currentTabInfo)")
    r = t.js(pre + "const n=tabmail.tabInfo.length;type('ab');await sleep(900);const a=[tabmail.tabInfo.length==n,field().validationMessage,field().value];field().value='x';field().dispatchEvent(new w3.Event('input'));const v=field().validationMessage;type('boh','Escape');return {a,v,e:field().value}")
    ok("parola troppo corta: avviso, nessuna scheda vuota", r["a"][0] and "tre lettere" in r["a"][1] and r["a"][2] == "ab" and r["v"] == "" and r["e"] == "", r)
    t.js(pre + "type('inesistente');await res(0)"); t.shot(f"{work}/ricerca-vuota.png"); t.js("tabmail.closeTab(tabmail.currentTabInfo)")
    r = t.js(pre + "field().focus();field().value='mezza par';add(A[0],8);await sleep(900);return {v:field().value,f:w3.document.activeElement==field()}", k["casa"])
    ok("posta in arrivo mentre si scrive: testo e cursore restano", r["v"] == "mezza par" and r["f"], r)
    r = t.js(pre + AM + "const P='gloda.show_as_list_by_default';const a=Services.prefs.getBoolPref(P);Services.prefs.setBoolPref(P,false);await ad.disable();await sleep(300);await ad.enable();await until(()=>w3.document.getElementById('dpList')?.children.length);const b=Services.prefs.getBoolPref(P);Services.prefs.setBoolPref(P,true);await ad.uninstall();await sleep(900);return [a,b,Services.prefs.getBoolPref(P)]")
    ok("opzione di Thunderbird: accesa una volta, scelta dell'utente rispettata, ripristinata alla fine", r == [True, False, False], r)

FAV = DRAG + """
const D=w3.document,bar=()=>[...D.querySelectorAll('#dpFav button:not(#dpHide)')],labels=()=>bar().map(b=>b.textContent),fav=n=>bar().find(b=>b.textContent.startsWith(n));
const on=()=>bar().filter(b=>b.getAttribute('aria-current')=='true').map(b=>b.textContent),frow=n=>[...w3.folderTree.querySelectorAll('li')].find(r=>r.name==n);
const evx=(t,n,x,dt)=>{const b=n.getBoundingClientRect();return n.dispatchEvent(new w3.DragEvent(t,{bubbles:true,cancelable:true,clientX:b.left+b.width*x,clientY:b.top+b.height/2,dataTransfer:dt}))};
const toBar=async(s,d,x)=>{const dt=new w3.DataTransfer();ev('dragstart',s,.5,dt);d??=D.getElementById('dpFav');evx('dragover',d,x??.9,dt);const m=[...d.classList].join();evx('drop',d,x??.9,dt);ev('dragend',s,.5,dt);await sleep(400);return m};
const favMenu=async n=>{const b=fav(n).getBoundingClientRect();fav(n).dispatchEvent(new w3.MouseEvent('contextmenu',{bubbles:true,cancelable:true,screenX:300,screenY:300}));const p=D.getElementById('dpContext');await until(()=>p.state=='open');const i=[...p.children].find(x=>x.label=='Togli dai preferiti');p.activateItem(i);await sleep(500)};
const wide=()=>[Math.round(D.getElementById('folderPane').getBoundingClientRect().width),Math.round(D.getElementById('threadPane').getBoundingClientRect().left)];
"""
def preferiti(t, k):
    r = t.js(FAV + "const h=D.querySelector('#dpFav .dp-hint')?.textContent,b=D.body.getBoundingClientRect(),f=D.getElementById('dpFav').getBoundingClientRect();return {h,gap:b.top-f.bottom,end:w3.innerHeight-b.bottom,f:f.height}")
    ok("barra vuota: suggerimento, finestra riempita giusta", "Trascina" in (r["h"] or "") and abs(r["gap"]) < 1 and abs(r["end"]) < 1 and r["f"] < 40, r)
    r = t.js(FAV + "pick('Studio Verdi');await sleep(400);const a=await toBar(frow('Clienti'));const b=await toBar(li('Personale'));const c=await toBar(li('Studio Verdi'),fav('Clienti'),.1);return {a,b,c,l:labels(),v:view(),flag:!!acc(A[0]).getChildNamed('Clienti').getFlag(F.Favorite)}", k["studio"])
    ok("trascinati cartella, gruppo e account", r["l"] == ["Studio Verdi (2)", "Clienti", "Personale (4)"] and r["a"] == "dp-end" and r["c"] == "dp-before" and r["flag"] and "Personale" in r["v"], r)
    r = t.js(FAV + "pick('Personale');await sleep(500);const a=on();fav('Clienti').click();await until(()=>w3.gFolder?.name=='Clienti');await sleep(200);const b=on(),rows1=rows();fav('Personale').click();await until(()=>w3.gFolder?.server.hidden&&w3.gDBView?.rowCount==4);return {a,b,rows1,c:on()}")
    ok("un clic e si e' nella cartella di un altro account", r["a"] == ["Personale (4)"] and r["b"] == ["Clienti"] and "Preventivi" in r["rows1"] and r["c"] == ["Personale (4)"], r)
    r = t.js(FAV + "await toBar(fav('Personale'),fav('Studio'),.1);const a=labels();add(A[0],5);await sleep(900);return {a,b:labels(),st:st().favs.length}", k["casa"])
    ok("riordino nella barra e contatore aggiornato", r["a"] == ["Personale (4)", "Studio Verdi (2)", "Clienti"] and r["b"][0] == "Personale (5)", r)
    r = t.js(FAV + "const i=inbox(A[0]);i.toggleFlag(F.Favorite);inbox(A[1]).toggleFlag(F.Favorite);await sleep(500);const a=labels();i.toggleFlag(F.Favorite);await sleep(500);return {a,b:labels()}", k["casa"], k["studio"])
    ok("voce 'Cartella preferita' di Thunderbird; nomi uguali distinti dall'account", len(r["a"]) == 5 and any("– Casa" in x for x in r["a"]) and any("– Studio Verdi" in x for x in r["a"]) and len(r["b"]) == 4 and "–" not in r["b"][3], r)
    r = t.js(FAV + "await favMenu('Studio Verdi');const it=await menu('Studio Verdi','Aggiungi ai preferiti');await sleep(500);const a=labels();await menu('Studio Verdi','Togli dai preferiti');await sleep(500);return {a,b:labels(),v:view()}")
    ok("menu: togli e aggiungi", r["a"][-1].startswith("Studio Verdi") and not any(x.startswith("Studio") for x in r["b"]) and "Studio Verdi" in r["v"], r)
    r = t.js(FAV + "pick('Personale');await sleep(500);const g=w3.folderTree.querySelector('li:not(.unselectable)');const n=g.name;await toBar(g);const a=labels();pick('Studio Verdi');await sleep(400);bar().at(-1).click();await until(()=>w3.gFolder?.server.hidden);return {n,a,b:on()}")
    ok("cartella unificata di un gruppo tra i preferiti", len(r["a"]) == 4 and "(5)" in r["a"][-1] and r["b"] == [r["a"][-1]], r)
    r = t.js(FAV + "const f=acc(A[0]).getChildNamed('Clienti');f.rename('Clienti nuovi',null);await sleep(900);return labels()", k["studio"])
    ok("cartella rinominata: resta tra i preferiti", "Clienti nuovi" in r and "Clienti" not in r, r)
    t.shot(f"{work}/preferiti.png")
    r = t.js(FAV + "const a=wide(),b=D.getElementById('dpHide');b.click();await sleep(300);const c=wide(),l=D.getElementById('dpHide').textContent;fav('Clienti').click();await until(()=>w3.gFolder?.name.startsWith('Clienti'));fav('Personale').click();await until(()=>w3.gDBView?.rowCount==5);return {a,c,l,foc:D.activeElement?.id}")
    ok("Nascondi: spazio ai messaggi, i preferiti funzionano ancora", r["a"][0] > 90 and r["c"] == [0, 0] and r["l"] == "Mostra", r)
    t.shot(f"{work}/nascosta.png")
    r = t.js(FAV + "const s=w3.paneLayout.folderPaneSplitter;s.toggleCollapsed();await sleep(300);const a=wide();s.toggleCollapsed();await sleep(300);const b=[wide()[0],D.getElementById('dpHide').textContent];D.getElementById('dpHide').click();await sleep(300);const c=wide();D.getElementById('dpHide').click();await sleep(300);return {a,b,c}")
    ok("d'accordo col comando di Thunderbird che nasconde le cartelle", r["a"][0] > 90 and r["b"] == [0, "Mostra"] and r["c"][0] > 90, r)
    r0 = t.js(FAV + "return labels()"); t.quit(); t.__init__(t.profile, t.port)
    r = t.js(FAV + "await sleep(500);return {l:labels(),w:wide()}")
    ok("riavvio: preferiti e barra nascosta ricordati", r["l"] == r0 and r["w"] == [0, 0], (r0, r))
    r = t.js(FAV + "tabmail.openTab('mail3PaneTab',{folderURI:inbox(A[0]).URI});const w=await until(()=>{const x=tabmail.currentAbout3Pane;return x!=w3&&x?.document.querySelectorAll('#dpFav button').length>2&&x});await sleep(300);const n=w.document.querySelectorAll('#dpFav').length;w.document.getElementById('dpHide').click();await sleep(400);const o=[wide()[0],w.document.getElementById('folderPane').getBoundingClientRect().width];tabmail.closeTab(tabmail.currentTabInfo);await sleep(300);D.getElementById('dpHide').click();await sleep(200);return {n,o,h:wide()[0]}", k["casa"])
    ok("altra scheda: stessa barra, Mostra vale per tutte", r["n"] == 1 and min(r["o"]) > 90 and r["h"] == 0, r)
    r = t.js(FAV + "await menu('Personale','Elimina');await sleep(900);return {l:labels(),favs:st().favs}")
    ok("gruppo eliminato: spariscono i suoi preferiti", r["l"] and not any("Personale" in x or "(5)" in x for x in r["l"]) and not any("invalid/g1" in x for x in r["favs"]), r)
    r = t.js(FAV + AM + "await ad.disable();await sleep(900);return {bar:!!D.getElementById('dpFav'),w:wide(),c:D.body.className,b:D.body.getBoundingClientRect().height==w3.innerHeight}")
    ok("disattivata da nascosta: la barra di serie si vede", not r["bar"] and r["w"][0] > 90 and "dp-" not in r["c"] and r["b"], r)

CUR = DRAG + """
const D=w3.document,S=()=>D.getElementById('dpSliders'),box=()=>D.getElementById('dpFocus'),fb=n=>[...box().querySelectorAll('.dp-f')].find(b=>b.textContent==n);
const subj=()=>{const o=[];for(let i=0;i<w3.gDBView.rowCount;i++)o.push(w3.gDBView.getMsgHdrAt(i).mime2DecodedSubject);return o.sort()};
const press=async(n,add=false)=>{fb(n).dispatchEvent(new w3.MouseEvent('click',{bubbles:true,cancelable:true,metaKey:add}));await sleep(500);return subj()};
const lit=()=>[...box().querySelectorAll('.dp-f[aria-pressed=true]')].map(b=>b.textContent);
const left=id=>Math.round(D.getElementById(id).getBoundingClientRect().left),wid=id=>Math.round(D.getElementById(id).getBoundingClientRect().width);
const names=()=>[...box().querySelectorAll('#dpContacts .dp-f')].map(b=>b.textContent);
const cmenu=async(n,v)=>{const p=D.getElementById('dpContext'),shown=new Promise(r=>p.addEventListener('popupshown',r,{once:true}));fb(n).dispatchEvent(new w3.MouseEvent('contextmenu',{bubbles:true,cancelable:true,screenX:300,screenY:300}));await shown;
const i=[...p.children].find(x=>x.label.includes(v));if(p.state=='open')p.activateItem(i);else i.doCommand();await sleep(600)};// un'altra finestra del Mac puo' chiudere il menu: la voce si aziona lo stesso
"""
def cursori(t, k):
    """Colonna dei filtri. Messaggi con date vere rispetto a oggi, etichette, allegato e contatti."""
    r = t.js(CUR + """const mail=(key,id,from,subject,days,extra)=>{const d=new Date();d.setHours(0,5,0,0);d.setDate(d.getDate()-days);const h=["Message-ID: <"+id+"@example.invalid>","Date: "+d.toUTCString().replace('GMT','+0000'),"From: "+from,"To: x@example.invalid","Subject: "+subject,"MIME-Version: 1.0"];
const body=extra?['Content-Type: multipart/mixed; boundary="zz"',"","--zz","Content-Type: text/plain","","Testo","--zz",'Content-Type: application/pdf; name="a.pdf"','Content-Disposition: attachment; filename="a.pdf"',"Content-Transfer-Encoding: base64","","JVBERi0=","--zz--",""]:["","Testo",""];
return inbox(key).QueryInterface(Ci.nsIMsgLocalMailFolder).addMessage([...h,...body].join("\\r\\n"))};
pick('Casa');await sleep(500);pick('Fotografia');await sleep(500);pick('Personale');await until(()=>w3.gDBView?.rowCount==4);for(const key of A.slice(0,2)){const f=inbox(key);f.deleteMessages([...f.messages],null,true,false,null,false)}await sleep(500);
const c=Cc['@mozilla.org/addressbook/cardproperty;1'].createInstance(Ci.nsIAbCard);c.primaryEmail='amica@example.invalid';c.setProperty('SecondEmail','amica.casa@example.invalid');c.displayName='Amica';MailServices.ab.getDirectoryFromId('ldap_2.servers.pab').addCard(c);
const a=mail(A[0],'t0','Amica <amica@example.invalid>','Oggi amica',0),b=mail(A[1],'t3','Capo <capo@example.invalid>','Tre giorni capo',3,true);mail(A[0],'t6','Capo <capo@example.invalid>','Sei giorni capo',6);mail(A[1],'t7','Altro <xcapo@example.invalid>','Sette giorni altro',7);mail(A[0],'t70','Amica <Amica.Casa@example.invalid>','Vecchio amica',70);
a.folder.markMessagesRead([a],true);b.folder.markMessagesFlagged([b],true);a.folder.addKeywordsToMessages([a],'$label1');b.folder.addKeywordsToMessages([b],'$label2');
pick('Personale');await until(()=>w3.gDBView?.rowCount==5);await sleep(300);const x0=left('threadPane');const v0=getComputedStyle?0:0;S().click();await sleep(300);
return {x0,x1:left('threadPane'),w:wid('dpFocus'),svg:[...D.querySelectorAll('#dpList svg')].every(x=>x.getBoundingClientRect().width==16),ord:left('folderPane')<left('dpFocus')&&left('dpFocus')<left('threadPane'),h:[...box().querySelectorAll('h2')].map(x=>x.textContent),lit:lit(),b:[...box().querySelectorAll('.dp-f')].map(x=>x.textContent)}""".replace("const v0=getComputedStyle?0:0;", ""), k["casa"], k["foto"])
    ok("i cursori aprono la colonna tra barra e messaggi", r["ord"] and r["svg"] and abs(r["x1"] - r["x0"] - r["w"]) <= 1 and r["h"] == ["Attributi", "Etichette", "Contatti preferiti", "Data"] and r["lit"] == ["Tutti"] and "Importante" in r["b"], r)
    r = t.js(CUR + "const o={};for(const n of ['Non letti','Letti','Con stella','Con allegati','Da persone in rubrica','Importante','Oggi','Ultimi 7 giorni'])o[n]=await press(n);o.lit=lit();o.off=[(await press('Ultimi 7 giorni')).length,lit()];o.m=await press('Questo mese');o.t=(await press('Tutti')).length;o.q=D.getElementById('quick-filter-bar').hidden;return o")
    ok("attributi: letti, non letti, stella, allegati, rubrica", r["Letti"] == ["Oggi amica"] and len(r["Non letti"]) == 4 and r["Con stella"] == ["Tre giorni capo"] == r["Con allegati"] and r["Da persone in rubrica"] == ["Oggi amica", "Vecchio amica"], r)
    today = time.localtime().tm_mday
    month = sorted(n for n, d in (("Oggi amica", 0), ("Tre giorni capo", 3), ("Sei giorni capo", 6), ("Sette giorni altro", 7)) if d < today)
    ok("date giuste, confini compresi; etichetta", r["Oggi"] == ["Oggi amica"] and r["Ultimi 7 giorni"] == ["Oggi amica", "Sei giorni capo", "Tre giorni capo"] and r["m"] == month and r["Importante"] == ["Oggi amica"], r)
    ok("un clic sceglie solo quello, un altro lo spegne, Tutti azzera", r["lit"] == ["Ultimi 7 giorni"] and r["off"] == [5, ["Tutti"]] and r["t"] == 5 and r["q"], r)
    r = t.js(CUR + """const plus=()=>box().querySelector('[data-dp-f=add]').click();const idx=s=>{for(let i=0;i<w3.gDBView.rowCount;i++)if(w3.gDBView.getMsgHdrAt(i).mime2DecodedSubject==s)return i};
w3.threadTree.selectedIndex=-1;await sleep(100);const h0=box().querySelector('.dp-hint').textContent;plus();await sleep(100);const h1=box().querySelector('.dp-hint').textContent;
w3.threadTree.selectedIndex=idx('Vecchio amica');await sleep(300);plus();plus();await sleep(400);
const hd=w3.gDBView.getMsgHdrAt(idx('Tre giorni capo')),dt=new w3.DataTransfer();dt.mozSetDataAt('text/x-moz-message',hd.folder.getUriForMsg(hd),0);const z=D.getElementById('dpContacts');evz('dragover',z,dt);const m=z.classList.contains('dp-into');evz('drop',D.getElementById('dpContacts'),dt);await sleep(500);
return {h0,h1,m,n:names(),st:st().contacts,hint:!!box().querySelector('.dp-hint'),tot:w3.gDBView.rowCount}""".replace("evz(", "((t,n,dt)=>n.dispatchEvent(new w3.DragEvent(t,{bubbles:true,cancelable:true,dataTransfer:dt})))("))
    ok("contatti: col pulsante + e trascinando un messaggio", "Trascina" in r["h0"] and "Prima scegli" in r["h1"] and r["m"] and r["n"] == ["Amica", "Capo"] and len(r["st"][0]["emails"]) == 2 and not r["hint"] and r["tot"] == 5, r)
    r = t.js(CUR + "const a=await press('Amica'),b=await press('Capo'),c=await press('Amica',true),d=await press('Non letti',true),l=lit(),e=await press('Ultimi 7 giorni',true),f=await press('Letti',true),l2=lit();return {a,b,c,d,l,e,f,l2}")
    ok("solo i messaggi di una persona, con tutti i suoi indirizzi", r["a"] == ["Oggi amica", "Vecchio amica"] and r["b"] == ["Sei giorni capo", "Tre giorni capo"], r)
    ok("Cmd+clic combina: persone insieme, non letti, periodo", len(r["c"]) == 4 and r["d"] == ["Sei giorni capo", "Tre giorni capo"] and r["e"] == ["Sei giorni capo", "Tre giorni capo"] and r["f"] == ["Oggi amica"] and "Non letti" not in r["l2"], r)
    r = t.js(CUR + "await press('Capo');pick('Casa');await until(()=>w3.gFolder?.URI==inbox(A[0]).URI&&w3.gDBView);await sleep(500);const a=[subj(),lit()];w3.quickFilterBar._showFilterBar(true);await sleep(200);D.getElementById('qfb-starred').click();await sleep(500);const b=subj();w3.quickFilterBar._showFilterBar(false);await sleep(500);const c=subj();pick('Personale');await until(()=>w3.gFolder?.server.hidden&&w3.gDBView?.rowCount==2);return {a,b,c,d:lit()}", k["casa"])
    ok("il filtro resta cambiando cartella, e convive col Filtro veloce", r["a"] == [["Sei giorni capo"], ["Capo"]] and r["b"] == [] and r["c"] == ["Sei giorni capo"] and r["d"] == ["Capo"], r)
    t.shot(f"{work}/cursori.png")
    r = t.js(CUR + "const m=t=>new Promise(r=>r(t));const dt=new w3.DataTransfer(),a=fb('Capo'),b=fb('Amica');const e=(t,n,y)=>{const q=n.getBoundingClientRect();n.dispatchEvent(new w3.DragEvent(t,{bubbles:true,cancelable:true,clientX:q.left+20,clientY:q.top+q.height*y,dataTransfer:dt}))};e('dragstart',a,.5);e('dragover',b,.1);const k=b.className;e('drop',b,.1);e('dragend',a,.5);await sleep(400);const n=names();await cmenu('Capo','Togli');return {k,n,n2:names(),l:lit(),tot:w3.gDBView.rowCount}")
    ok("contatti riordinati; togliendo quello attivo il filtro si spegne", "dp-before" in r["k"] and r["n"] == ["Capo", "Amica"] and r["n2"] == ["Amica"] and r["l"] == ["Tutti"] and r["tot"] == 5, r)
    r = t.js(CUR + """const {GlodaMsgIndexer}=ChromeUtils.importESModule('resource:///modules/gloda/IndexMsg.sys.mjs');const {GlodaIndexer}=ChromeUtils.importESModule('resource:///modules/gloda/GlodaIndexer.sys.mjs');for(const x of A.map(inbox))GlodaMsgIndexer.indexFolder(x,{force:true});await sleep(500);await until(()=>!GlodaIndexer.indexing);await sleep(300);
const n=tabmail.tabInfo.length;await cmenu('Amica','ogni cartella');const w=await until(()=>{const y=tabmail.currentTabInfo.chromeBrowser?.contentWindow;return y!=w3&&y?.gViewWrapper?.isSynthetic&&y.gDBView?.rowCount==2&&y});const o={t:tabmail.currentTabInfo.title,c:!!w.document.getElementById('dpFocus'),n:tabmail.tabInfo.length-n};tabmail.closeTab(tabmail.currentTabInfo);return o""", k["casa"], k["foto"])
    ok("tutti i messaggi di una persona, in ogni cartella", r["t"] == "Amica" and not r["c"] and r["n"] == 1, r)
    r = t.js(CUR + "const P='layout-classic layout-vertical layout-wide'.split(' '),o={};const old=Services.prefs.getIntPref('mail.pane_config.dynamic');for(const i of [0,1,2]){Services.prefs.setIntPref('mail.pane_config.dynamic',i);await sleep(300);const b=D.getElementById('messagePane').getBoundingClientRect(),h=D.getElementById('threadPane').getBoundingClientRect(),f=D.getElementById('dpFocus').getBoundingClientRect();o[i]=[D.body.className,f.width,Math.abs(h.left-f.right)<3,h.width>150&&h.height>100,b.right<=w3.innerWidth+1&&b.bottom<=w3.innerHeight+1]}Services.prefs.setIntPref('mail.pane_config.dynamic',old);D.getElementById('dpHide').click();await sleep(200);o.hid=[left('dpFocus'),wid('dpFocus')];D.getElementById('dpHide').click();return o")
    ok("tre disposizioni di Thunderbird, e barra nascosta", all(r[i][1] == 176 and r[i][2] and r[i][3] and r[i][4] for i in "012") and r["hid"] == [0, 176], r)
    r = t.js(CUR + "await press('Non letti');const a=subj().length;box().querySelector('[data-dp-f=close]').click();await sleep(500);const b=[subj().length,wid('dpFocus')];S().click();await sleep(300);return {a,b,l:lit()}")
    ok("chiusa la colonna, nessun filtro resta nascosto", r["a"] == 3 and r["b"] == [5, 0] and r["l"] == ["Tutti"], r)
    t.quit(); t.__init__(t.profile, t.port)
    r = t.js(CUR + AM + "const a=[wid('dpFocus'),names(),lit()];await press('Amica');const n=w3.gDBView.rowCount;await ad.disable();await sleep(900);const {QuickFilterManager:Q}=ChromeUtils.importESModule('resource:///modules/QuickFilterManager.sys.mjs');w3.folderTree.updateSelection(w3.folderPane.getRowForFolder(inbox(A[0])));await until(()=>w3.gDBView?.rowCount==3);return {a,n,l:!!box(),c:D.body.className,q:!!Q.filterDefsByName.duePannelli}", k["casa"])
    ok("riavvio: contatti ricordati, nessun filtro; disattivata: nessun resto", r["a"] == [176, ["Amica"], ["Tutti"]] and r["n"] == 2 and not r["l"] and "dp-" not in r["c"] and not r["q"], r)

def inglese(t, k):
    """Con Thunderbird non in italiano i testi dell'estensione sono in inglese (la lingua si finge nel pacchetto)."""
    en = f"{work}/barra-en.xpi"
    with zipfile.ZipFile(xpi) as a, zipfile.ZipFile(en, "w") as b:
        for n in a.namelist():
            d = a.read(n)
            if n == "api/api.js":
                assert d.count(b'startsWith("it")') == 1; d = d.replace(b'startsWith("it")', b'startsWith("xx")')
            b.writestr(n, d)
    t.js(READY + AM + "const s=Services.prefs.getStringPref(STATE);await ad.uninstall();await sleep(800);Services.prefs.setStringPref(STATE,s)")
    t.install(en)
    r = t.js("await sleep(1200);" + READY + """const D=w3.document;D.getElementById('dpSliders').click();await sleep(500);
const o=[];for(const n of D.querySelectorAll('#dpAccounts .dp-title,#dpFoldersTitle,#dpSearch input,#dpBolt,#dpSliders,#dpFocus,#dpFocus *,#dpHide,.dp-hint'))
 for(const x of [n.title,n.placeholder,n.getAttribute('aria-label'),[...n.childNodes].filter(c=>c.nodeType==3).map(c=>c.data).join('')]) if(x) o.push(x);
const tags=Cc['@mozilla.org/messenger/tagservice;1'].getService(Ci.nsIMsgTagService).getAllTags().map(x=>x.tag);
o.push(...await labels('Personale'),...await labels('Fotografia'),...await labels('Studio Verdi'));
return o.filter(x=>!tags.some(y=>x.startsWith(y)))""".replace("const D=", """const labels=async n=>{const l=[...w3.document.querySelectorAll('#dpList li')].find(x=>x.title==n);const q=l.getBoundingClientRect();
l.dispatchEvent(new w3.MouseEvent('contextmenu',{bubbles:true,cancelable:true,screenX:300,screenY:300,clientX:q.x+5,clientY:q.y+5}));const p=w3.document.getElementById('dpContext');const a=[...p.querySelectorAll('menuitem')].map(x=>x.getAttribute('label'));p.hidePopup();await sleep(200);return a};const D=""", 1))
    t.shot(f"{work}/inglese.png")
    it = [x for x in r if re.search(r"\b(di|dei|delle|con|posta|letti|cartelle|tutti|tutte|togli|aggiungi|sposta|gruppo|mostra|nascondi|chiudi|data|etichette|oggi|mese|qui|clic|filtri)\b", x, re.I)]
    ok("inglese: nessun testo italiano, etichette e menu tradotti", not it and {"Accounts", "Folders", "Search all folders", "Unread", "Date", "Hide", "Rename group…", 'Remove from "Personale"', 'Move to "Personale"', "Add to favorites"} <= set(r), {"it": it, "r": r})

SCEN = {"gruppo": gruppo, "navigazione": navigazione, "rimozione": rimozione, "sposta": sposta, "finestra": finestra, "riordino": riordino, "aggiorna": aggiorna, "fulmine": fulmine, "icone": icone, "ricerca": ricerca, "preferiti": preferiti, "cursori": cursori, "inglese": inglese}
if len(sys.argv) > 2:
    name = sys.argv[2]; prof = f"{work}/{name}"
    t = TB_(prof, 2900 + list(SCEN).index(name))
    try: SCEN[name](t, json.load(open(f"{work}/chiavi.json")))
    except Exception as e:
        bad += 1; print("INTERROTTO", str(e)[:600])
    finally:
        try: print("console:", json.dumps(t.errors()["errori"], indent=1, ensure_ascii=False)[:2500])
        except Exception as e: print("console non leggibile", str(e)[:200])
        t.quit()
    sys.exit(bool(bad))

os.makedirs(work, exist_ok=True)
for d in ["base", *SCEN]: shutil.rmtree(f"{work}/{d}", ignore_errors=True)
if os.path.exists(xpi): os.remove(xpi)
subprocess.run(["zip", "-qr", xpi, ".", "-x", ".*"], cwd=f"{here}/../estensione", check=True)
t = TB_(base)
try:
    keys = t.js(SETUP); json.dump(keys, open(f"{work}/chiavi.json", "w"))
    t.js("Services.prefs.setStringPref('extensions.duepannelli.state',JSON.stringify({groups:[{id:'g1',name:'Personale',open:true,accounts:A}],sel:null,uri:null}))", keys["casa"], keys["foto"])
    t.install(xpi)
finally: t.quit()
for n in SCEN: shutil.copytree(base, f"{work}/{n}", ignore=shutil.ignore_patterns("parent.lock", ".parentlock", "lock"))
ps = {n: subprocess.Popen([sys.executable, __file__, work, n], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for n in SCEN}
res = 0
for n, p in ps.items():
    o = p.communicate(timeout=100)[0]; res |= p.returncode; print(f"== {n}\n{o}")
sys.exit(res)
