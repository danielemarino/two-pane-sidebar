"""Se un aggiornamento di Thunderbird rompe l'estensione, deve tornare la barra di serie.
python3 guasto.py <cartella di lavoro> [parte del nome]: usa il profilo preparato da prova.py (stessa cartella).
Ogni prova finge che Thunderbird abbia rinominato un pezzo interno, poi avvia un profilo a parte.
Esiti ammessi: barra nostra che funziona anche dopo clic e posta nuova, oppure barra di serie usabile."""
import json, os, re, shutil, sys, zipfile
from concurrent.futures import ThreadPoolExecutor
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(__file__))
from tb import TB_
here = os.path.dirname(os.path.abspath(__file__)); work = os.path.abspath(sys.argv[1])
only = sys.argv[2] if len(sys.argv) > 2 else ""
ID = "barra-due-pannelli@dm.net"
src = open(f"{here}/../estensione/api/api.js", encoding="utf-8").read()

NAMES = ["folderPane._createFolderRow", "folderPane._createServerRow", "folderPane._getSubFolders", "folderPane._modes", "folderPane._onSelect",
         "folderPane.activeModes", "folderPane.getRowForFolder", "folderPane?.isInitialized", "folderTree.updateSelection", "folderTree.selectedRow",
         "mode.containerList", "row.childList", "win.displayFolder", "win.openingState", "win.gFolder", "win.tabOrWindow", "win.windowUtils", "win.paneLayout", "paneLayout.folderPaneSplitter", "splitter.isCollapsed", "folder.localizedName", "win.quickFilterBar", "quick.updateSearch", "quick?.updateSearch", "quick.onFolderChanged", "QuickFilterManager.defineFilter", "QuickFilterManager.filterDefsByName", "MailServices.tags.getAllTags",
         "FolderUtils.compareFolders", "XULStoreUtils.getValue", "XULStoreUtils.setValue", "MailServices.accounts.accounts", "MailServices.accounts.findServer",
         "MailServices.folderLookup.getFolderForURL", "MailServices.mailSession.AddFolderListener", "VirtualFolderHelper.createNewVirtualFolder",
         "VirtualFolderHelper.wrapVirtualFolder", "ExtensionSupport.registerWindowListener", "tabmail.registerTabMonitor", "tabmail.tabInfo"]
CASES = {"nessun guasto": src}
for n in NAMES: CASES[n] = re.sub(re.escape(n) + r"\b", n + "Rotto", src)
for m in sorted(set(re.findall(r'resource:///modules/([\w/]+)\.sys\.mjs', src))): CASES["modulo " + m] = src.replace(m + ".sys.mjs", m + "Rotto.sys.mjs")
CASES["contenitore folderPaneContext"] = src.replace('"folderPaneContext"', '"folderPaneContextRotto"')
CASES["finestra messenger.xhtml"] = src.replace("content/messenger.xhtml", "content/messengerRotto.xhtml")
CASES["script illeggibile"] = src + "\n}"
# Guasti che arrivano solo dopo l'aggancio, a barra gia' visibile.
# Si rompe solo l'uso che ne fa l'estensione: le funzioni di Thunderbird restano sane.
late = lambda what: src.replace("  function refresh() {", f"  function refresh() {{\n    mode.containerList.replaceChildren();\n    {what};", 1)
CASES["guasto tardivo: righe"] = late("folderPane._createFolderRowRotto(MODE, null)")
CASES["guasto tardivo: elenco account"] = late("list.replaceChildren(); model.itemsRotto()")
HID = lambda code: code.replace("  const save = () =>", "  state.hidden = true;\n  const save = () =>", 1)
CASES["nascosta, guasto all'avvio"] = HID(src.replace("folderPane._createFolderRow", "folderPane._createFolderRowRotto"))
CASES["nascosta, guasto tardivo"] = HID(late("folderPane._createFolderRowRotto(MODE, null)"))
CASES["sottocartelle vuote"] = src.replace("folderPane._getSubFolders(folder)", "[]")
for n, s in CASES.items(): assert n == "nessun guasto" or s != src, f"guasto non applicato: {n}"

PROBE = """
await until(()=>w3?.folderPane?.isInitialized&&!w3.openingState);
const q=s=>w3.document.querySelector(s),ours=()=>!!q('#dpAccounts');
await until(()=>ours()&&q('#dpList')?.children.length,3000).catch(()=>{});await sleep(400);
const rows=()=>[...w3.folderTree.querySelectorAll('li:not(.unselectable)')].filter(r=>r.getClientRects().length).map(r=>r.name);
const acc=k=>MailServices.accounts.getAccount(k).incomingServer.rootFolder,inbox=k=>acc(k).getFolderWithFlags(Ci.nsMsgFolderFlags.Inbox);
const o={start:ours()},bad=[];
if(ours()){
 const pick=n=>{const l=[...w3.document.querySelectorAll('#dpList li')].find(x=>x.querySelector('.dp-name').textContent==n);l.querySelector('.dp-name').click()};
 const step=async(name,f)=>{if(!ours())return;try{await f()}catch(e){if(ours())bad.push(name+': '+String(e).slice(0,140))}};
 await step('account',async()=>{pick('Studio Verdi');await until(()=>!ours()||w3.gFolder?.URI==inbox(A[0]).URI&&w3.gDBView?.rowCount==2&&(w3.document.body.classList.contains('dp-hidden')||rows().includes('Preventivi')),2500)});
 await step('gruppo',async()=>{pick('Personale');await until(()=>!ours()||w3.gFolder?.server.hidden&&w3.gDBView?.rowCount==4,2500)});
 await step('posta nuova',async()=>{inbox(A[1]).QueryInterface(Ci.nsIMsgLocalMailFolder).addMessage("Message-ID: <nuovo@example.invalid>\\r\\nDate: Thu, 25 Dec 2026 11:00:00 +0100\\r\\nFrom: a@example.invalid\\r\\nTo: x@example.invalid\\r\\nSubject: Nuovo\\r\\n\\r\\nTesto\\r\\n");
  await sleep(600);await until(()=>!ours()||w3.gDBView?.rowCount==5&&(w3.document.body.classList.contains('dp-hidden')||rows().length>3),2500)});
 await sleep(300);
}
o.ours=ours();
if(!o.ours){
 if(!(q('#folderPane').getBoundingClientRect().width>90))bad.push('barra di serie non visibile');
 for(const s of ['#dpFav','#dpAccounts','#dpFoldersTitle','#dpFoot','#dpContext'])if(q(s))bad.push('resto '+s);
 if(String(w3.folderPane.activeModes)!='all')bad.push('modi '+w3.folderPane.activeModes);
 const r=rows();for(const n of ['Studio Verdi','Casa','Fotografia'])if(!r.includes(n))bad.push('manca '+n);
 const li=w3.folderPane.getRowForFolder(inbox(A[0]));
 if(!li)bad.push('manca Inbox');else{li.querySelector('.name').click();await until(()=>w3.gFolder?.URI==inbox(A[0]).URI&&w3.gDBView?.rowCount==2,2500).catch(()=>bad.push('Inbox non si apre: '+w3.gFolder?.URI))}
}
o.store=Services.xulStore.getValue('chrome://messenger/content/messenger.xhtml','folderTree','mode');if(o.store.includes('duepannelli'))bad.push('modo salvato '+o.store);
o.posta=A.map(k=>inbox(k).getTotalMessages(false));if(o.posta[0]!=2||o.posta[1]<2||o.posta[2]!=2)bad.push('posta '+o.posta);
o.bad=bad;return o;"""

keys = json.load(open(f"{work}/chiavi.json")); order = [keys["studio"], keys["casa"], keys["foto"]]
def run(job):
    i, (name, code) = job; prof = f"{work}/guasto{i}"
    shutil.rmtree(prof, ignore_errors=True)
    shutil.copytree(f"{work}/base", prof, ignore=shutil.ignore_patterns("parent.lock", ".parentlock", "lock", "startupCache", "out.log"))
    # Al riavvio Thunderbird trova un pacchetto cambiato: come una barra vecchia su un Thunderbird nuovo.
    with zipfile.ZipFile(f"{prof}/extensions/{ID}.xpi", "w") as z:
        for f in ["manifest.json", "background.js", "api/schema.json", "_locales/en/messages.json", "_locales/it/messages.json"]: z.write(f"{here}/../estensione/{f}", f)
        z.writestr("api/api.js", code)
    t = None
    try:
        t = TB_(prof, 2930 + i); r = t.js(PROBE, *order); e = t.errors()
        r["v"] = e["addon"] and e["addon"]["active"]; r["err"] = [x[:230] for x in e["errori"]]
    except Exception as ex: r = {"bad": ["INTERROTTO " + str(ex)[:300]], "err": []}
    finally:
        if t: t.quit()
    shutil.rmtree(prof, ignore_errors=True)
    return name, r
jobs = [(i, c) for i, c in enumerate(CASES.items()) if only in c[0]]
fail = 0
with ThreadPoolExecutor(6) as ex: res = list(ex.map(run, jobs))
for name, r in res:
    if name == "nessun guasto" and not r.get("ours"): r["bad"].append("la barra nostra doveva esserci")
    fail += bool(r["bad"]); how = "barra nostra" if r.get("ours") else "barra di serie" + (" (dopo l'aggancio)" if r.get("start") else "")
    print(("FALLITO " if r["bad"] else "OK      ") + f"{name}: {how}", *r["bad"], sep=" | ")
    if r["bad"]: print("         ", r["err"][-2:])
print(f"{len(res) - fail} su {len(res)}")
sys.exit(bool(fail))
