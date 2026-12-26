/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at https://mozilla.org/MPL/2.0/. */
"use strict";
// Un file solo: Thunderbird 162 non carica script secondari da un pacchetto .xpi.

/* Stato condiviso: account, gruppi e cartelle virtuali dei gruppi. */
var { MailServices } = ChromeUtils.importESModule("resource:///modules/MailServices.sys.mjs");
var { VirtualFolderHelper } = ChromeUtils.importESModule("resource:///modules/VirtualFolderWrapper.sys.mjs");
var { setTimeout, clearTimeout } = ChromeUtils.importESModule("resource://gre/modules/Timer.sys.mjs");

// Testi in italiano se Thunderbird e' in italiano, altrimenti in inglese.
var IT = Services.locale.appLocaleAsBCP47.startsWith("it");
var L = (it, en) => IT ? it : en;
var COMBINE = L("clic per combinare più filtri", "click to combine filters");
var ADD_KEY = Services.appinfo.OS == "Darwin" ? "Cmd" : "Ctrl";

var PREF = "extensions.duepannelli.state";
var LIST_PREF = "gloda.show_as_list_by_default"; // "Mostra i risultati di ricerca come un elenco semplice"
var HOST = "due-pannelli.invalid";
var F = Ci.nsMsgFolderFlags;
var TYPES = [["Inbox", F.Inbox], ["Archives", F.Archive], ["Drafts", F.Drafts], ["Templates", F.Templates],
  ["Sent", F.SentMail], ["Junk", F.Junk], ["Trash", F.Trash]];
var SPECIAL = TYPES.reduce((all, t) => all | t[1], F.Queue);

function createModel() {
  const panes = new Set();
  let state = { groups: [], order: null, unreadOnly: false, sel: null, uri: null };
  try {
    state = { ...state, ...JSON.parse(Services.prefs.getStringPref(PREF, "{}")) };
  } catch (ex) {
    console.error(ex);
  }
  const save = () => Services.prefs.setStringPref(PREF, JSON.stringify(state));

  // Una volta sola: la ricerca globale apre subito l'elenco dei messaggi. Se poi l'utente
  // toglie la spunta nelle Impostazioni, la sua scelta resta.
  if (state.listSearch === undefined) {
    state.listSearch = !Services.prefs.prefHasUserValue(LIST_PREF);
    if (state.listSearch) Services.prefs.setBoolPref(LIST_PREF, true);
    save();
  }

  const scopes = new Map(); // cartella virtuale -> quante volte sono cambiate le sue fonti

  let timer = 0;
  const refresh = () => {
    clearTimeout(timer);
    timer = setTimeout(() => panes.forEach(p => p.refresh()), 50);
  };

  const accounts = () => MailServices.accounts.accounts.filter(({ incomingServer: s }) =>
    s && !s.hidden && s.type != "im" &&
    !(s instanceof Ci.nsIPop3IncomingServer && s.deferredToAccount));
  const byKey = key => accounts().find(a => a.key == key);
  const group = id => state.groups.find(g => g.id == id);
  const members = id => (group(id)?.accounts ?? [id]).map(byKey).filter(Boolean);

  const findServer = () => MailServices.accounts.findServer("nobody", HOST, "none");
  function groupRoot(id, create) {
    let server = findServer();
    if (!server) {
      if (!create) return null;
      server = MailServices.accounts.createIncomingServer("nobody", HOST, "none");
      server.hidden = true;
      MailServices.accounts.createAccount().incomingServer = server;
    }
    server.prettyName = L("Gruppi", "Groups");
    const root = server.rootFolder.QueryInterface(Ci.nsIMsgLocalMailFolder);
    return root.getChildWithURI(`${root.URI}/${id}`, false, false) ??
      (create ? root.createLocalSubfolder(id) : null);
  }

  /** Cartelle vere di un tipo. Per Inbox niente sottocartelle: restano sotto il loro account. */
  function sources(id, flag) {
    const out = [];
    const walk = folder => {
      for (const sub of folder.subFolders) {
        if (!(sub.flags & (SPECIAL | F.Virtual))) {
          out.push(sub);
          walk(sub);
        }
      }
    };
    for (const { incomingServer } of members(id)) {
      for (const folder of incomingServer.rootFolder.getFoldersWithFlags(flag)) {
        if (folder.flags & F.Virtual) continue;
        out.push(folder);
        if (flag != F.Inbox) walk(folder);
      }
    }
    return [...new Set(out)];
  }

  /** Crea o riallinea le cartelle virtuali del gruppo. Restituisce [{folder, sources}]. */
  function groupFolders(id) {
    const root = groupRoot(id, true);
    const out = [];
    let changed = false;
    for (const [name, flag] of TYPES) {
      const real = sources(id, flag);
      let folder = root.getChildWithURI(`${root.URI}/${name}`, false, true);
      if (!folder && !real.length) continue;
      if (!folder) {
        // Senza "searchFolderFlag": quella proprieta' serve alle cartelle unificate di
        // Thunderbird, che raccolgono da ogni account. Qui conta solo il gruppo.
        folder = VirtualFolderHelper.createNewVirtualFolder(name, root, real, "ALL", false).virtualFolder;
        folder.setFlag(flag);
        changed = true;
      } else {
        const wrapper = VirtualFolderHelper.wrapVirtualFolder(folder);
        const key = list => list.map(f => f.URI).sort().join("|");
        if (wrapper.searchFolderURIs.split("|").sort().join("|") != key(real)) {
          wrapper.searchFolders = real;
          scopes.set(folder.URI, (scopes.get(folder.URI) ?? 0) + 1);
          changed = true;
        }
        wrapper.cleanUpMessageDatabase();
      }
      if (real.length) out.push({ folder, sources: real });
    }
    if (changed) MailServices.accounts.saveVirtualFolders();
    return out;
  }

  function removeGroupFolders(id) {
    const root = groupRoot(id, false);
    if (root) {
      root.parent.propagateDelete(root, true);
      MailServices.accounts.saveVirtualFolders();
    }
  }

  // Il filtro "non letti" ignora le cartelle che ripetono altri messaggi (l'Archivio di Gmail
  // contiene anche Inbox) o dove i non letti non interessano (Spam, Cestino, Inviata, Bozze).
  const IGNORED = SPECIAL & ~F.Inbox;
  const hasUnread = folder => !(folder.flags & (IGNORED | F.Virtual)) && folder.getNumUnread(false) > 0;
  function anyUnread(id) {
    const look = folder => folder.subFolders.some(f => !(f.flags & (IGNORED | F.Virtual)) && (hasUnread(f) || look(f)));
    return members(id).some(a => look(a.incomingServer.rootFolder));
  }

  function unread(id) {
    let sum = 0;
    for (const { incomingServer } of members(id)) {
      const root = incomingServer.rootFolder;
      const inbox = root.getFolderWithFlags(F.Inbox);
      sum += inbox && incomingServer.type != "none" ? Math.max(0, inbox.getNumUnread(false)) : Math.max(0, root.getNumUnread(true));
    }
    return sum;
  }

  /**
   * Gruppi e account da mostrare. Finche' non si riordina nulla vale l'ordine di Thunderbird, con
   * ogni gruppo al posto del suo primo membro. Poi vale state.order; gli account nuovi vanno in fondo.
   */
  function items() {
    const out = [];
    for (const { key } of accounts()) {
      const g = state.groups.find(x => x.accounts.includes(key));
      if (!g) out.push(key);
      else if (!out.includes(g)) out.push(g);
    }
    out.push(...state.groups.filter(g => !out.includes(g)));
    if (!state.order) return out;
    const rank = item => {
      const i = state.order.indexOf(item.id ?? item);
      return i < 0 ? Infinity : i;
    };
    const known = out.filter(x => rank(x) < Infinity).sort((x, y) => rank(x) - rank(y));
    return [...known, ...out.filter(x => rank(x) == Infinity)];
  }
  const topOrder = () => items().map(x => x.id ?? x);

  /** Toglie l'account dal suo gruppo. Con un ordine scelto a mano, resta subito sotto quel gruppo. */
  function assign(key, groupId) {
    const from = state.groups.find(g => g.accounts.includes(key));
    if (state.order) {
      const order = topOrder().filter(id => id != key);
      if (!groupId) order.splice(order.indexOf(from?.id) + 1 || order.length, 0, key);
      state.order = order;
    }
    for (const g of state.groups) g.accounts = g.accounts.filter(k => k != key);
    group(groupId)?.accounts.push(key);
    save();
    refresh();
  }

  /** Sposta un gruppo o un account. where: "before", "after", "into" (dentro un gruppo), "end". */
  function move(id, targetId, where) {
    if (id == targetId) return;
    const into = where == "into" ? group(targetId) : null;
    const beside = where == "end" || group(id) ? null : state.groups.find(g => g.accounts.includes(targetId));
    const order = topOrder().filter(x => x != id);
    for (const g of state.groups) g.accounts = g.accounts.filter(k => k != id);
    const place = (list, target) => {
      const i = list.indexOf(target);
      list.splice(i < 0 ? list.length : i + (where == "after" ? 1 : 0), 0, id);
    };
    if (into) into.accounts.push(id);
    else if (beside) place(beside.accounts, targetId);
    else place(order, where == "end" ? null : targetId);
    state.order = order;
    save();
    refresh();
  }

  /**
   * Preferiti della barra in alto: id di gruppi e account, URI di cartelle. Per le cartelle vale il
   * segno "Cartella preferita" di Thunderbird, cosi' funziona anche il suo menu; state.favs da' l'ordine.
   */
  function favorites() {
    const roots = [...accounts().map(a => a.incomingServer.rootFolder), findServer()?.rootFolder];
    const folders = roots.flatMap(root => root ? root.getFoldersWithFlags(F.Favorite) : []).map(f => f.URI);
    const saved = state.favs ?? [];
    return [...saved.filter(id => group(id) || byKey(id) || folders.includes(id)), ...folders.filter(uri => !saved.includes(uri))];
  }
  /** Aggiunge o sposta un preferito accanto a targetId; senza targetId va in fondo. */
  function addFavorite(id, targetId, where) {
    if (id == targetId) return;
    const list = favorites().filter(x => x != id);
    const i = list.indexOf(targetId);
    list.splice(i < 0 ? list.length : i + (where == "after" ? 1 : 0), 0, id);
    state.favs = list;
    if (id.includes("://")) MailServices.folderLookup.getFolderForURL(id)?.setFlag(F.Favorite);
    save();
    refresh();
  }
  function removeFavorite(id) {
    state.favs = favorites().filter(x => x != id);
    if (id.includes("://")) MailServices.folderLookup.getFolderForURL(id)?.clearFlag(F.Favorite);
    save();
    refresh();
  }

  /**
   * Il nostro filtro nel motore di Thunderbird. Valore: { attrs, tags, contacts, date }; tra sezioni
   * vale "e", tra etichette e tra contatti vale "o". Se il motore cambia restano senza filtri, non senza barra.
   */
  let filterEngine = null;
  try {
    const { QuickFilterManager } = ChromeUtils.importESModule("resource:///modules/QuickFilterManager.sys.mjs");
    if (QuickFilterManager.filterDefsByName[FILTER]) QuickFilterManager.killFilter(FILTER);
    const add = (creator, terms, attrib, op, set, first = true, last = true) => {
      const term = creator.createTerm();
      const value = term.value;
      term.attrib = value.attrib = attrib;
      set(value);
      term.value = value;
      term.op = op;
      term.booleanAnd = first;
      term.beginsGrouping = first && !last;
      term.endsGrouping = last && !first;
      terms.push(term);
    };
    const anyOf = (creator, terms, attrib, op, list) =>
      list.forEach((str, i) => add(creator, terms, attrib, op, v => { v.str = str; }, i == 0, i == list.length - 1));
    QuickFilterManager.defineFilter({
      name: FILTER,
      domId: "dpFocusFilter", // nessun pulsante di serie lo rappresenta
      propagateState: value => value, // resta cambiando cartella
      clearState: value => [value, false], // Esc e la chiusura del Filtro veloce non lo toccano
      appendTerms(creator, terms, { attrs, tags, contacts, date }) {
        for (const [name, stock, value] of ATTRS) {
          if (attrs.includes(name)) QuickFilterManager.filterDefsByName[stock].appendTerms(creator, terms, value);
        }
        anyOf(creator, terms, Ci.nsMsgSearchAttrib.Keywords, Ci.nsMsgSearchOp.Contains, tags);
        const emails = (state.contacts ?? []).filter(c => contacts.includes(c.emails[0])).flatMap(c => c.emails);
        anyOf(creator, terms, Ci.nsMsgSearchAttrib.Sender, Ci.nsMsgSearchOp.Is, emails);
        const before = DATES.find(d => d[0] == date)?.[2](new Date());
        if (before) add(creator, terms, Ci.nsMsgSearchAttrib.Date, Ci.nsMsgSearchOp.IsAfter, v => { v.date = before.getTime() * 1000; });
      },
    });
    filterEngine = QuickFilterManager;
  } catch (ex) {
    console.error("Barra a due pannelli: filtri non disponibili.", ex);
  }

  /** Aggiunge ai preferiti il mittente di un messaggio, con tutti gli indirizzi che ha in rubrica. */
  function addContact(hdr) {
    const [from] = MailServices.headerParser.parseDecodedHeader(hdr.mime2DecodedAuthor);
    if (!from?.email) return;
    const card = MailServices.ab.cardForEmailAddress(from.email);
    const emails = [...new Set([from.email, ...card?.emailAddresses ?? []].map(e => e.toLowerCase()))];
    state.contacts ??= [];
    if (state.contacts.some(c => c.emails.some(e => emails.includes(e)))) return;
    state.contacts.push({ name: card?.displayName || from.name || from.email, emails });
    save();
    refresh();
  }
  function moveContact(id, targetId, where) {
    const list = state.contacts.filter(c => c.emails[0] != id);
    const i = list.findIndex(c => c.emails[0] == targetId);
    if (i < 0) return;
    list.splice(i + (where == "after" ? 1 : 0), 0, state.contacts.find(c => c.emails[0] == id));
    state.contacts = list;
    save();
    refresh();
  }

  const listener = {
    QueryInterface: ChromeUtils.generateQI(["nsIFolderListener"]),
    onFolderAdded: refresh, onFolderRemoved: refresh,
    onMessageAdded() {}, onMessageRemoved() {},
    onFolderPropertyChanged: refresh, onFolderBoolPropertyChanged() {},
    onFolderPropertyFlagChanged() {}, onFolderEvent() {}, onFolderUnicharPropertyChanged() {},
    onFolderIntPropertyChanged(folder, property) {
      if (property == "FolderFlag" || property == "TotalUnreadMessages" && !folder.server.hidden) refresh();
    },
  };
  MailServices.mailSession.AddFolderListener(listener, Ci.nsIFolderListener.all);
  Services.prefs.addObserver("mail.accountmanager.accounts", refresh);
  Services.prefs.addObserver("mailnews.tags.", refresh);

  return {
    F, SPECIAL, scopes, state, save, panes, accounts, byKey, group, members, items, groupFolders, unread, hasUnread, anyUnread, assign, move, refresh,
    favorites, addFavorite, removeFavorite, hasFilters: !!filterEngine, addContact, moveContact,
    addGroup(name, key) {
      let n = 1;
      while (group(`g${n}`)) n++;
      if (state.order) state.order = topOrder().flatMap(x => x == key ? [`g${n}`, key] : [x]);
      const parent = state.groups.find(g => g.accounts.includes(key));
      if (state.order && parent) state.order.splice(state.order.indexOf(parent.id) + 1, 0, `g${n}`);
      state.groups.push({ id: `g${n}`, name, open: true, accounts: [] });
      assign(key, `g${n}`);
      return `g${n}`;
    },
    renameGroup(id, name) { group(id).name = name; save(); refresh(); },
    deleteGroup(id) {
      if (state.order) state.order = topOrder().flatMap(x => x == id ? members(id).map(a => a.key) : [x]);
      state.groups = state.groups.filter(g => g.id != id);
      state.favs = state.favs?.filter(x => x != id && !x.startsWith(`${findServer()?.rootFolder.URI}/${id}/`));
      if (state.sel == id) state.sel = null;
      save();
      panes.forEach(p => p.refresh()); // prima si lascia la cartella, poi la si elimina
      removeGroupFolders(id);
    },
    /** Dove si vede una cartella: id del gruppo o dell'account. */
    ownerOf(folder) {
      if (folder.server.hidden) {
        return state.groups.find(g => folder.URI.startsWith(`${findServer()?.rootFolder.URI}/${g.id}/`))?.id ?? null;
      }
      return accounts().find(a => a.incomingServer == folder.server)?.key ?? null;
    },
    destroy(removeData) {
      clearTimeout(timer);
      MailServices.mailSession.RemoveFolderListener(listener);
      Services.prefs.removeObserver("mail.accountmanager.accounts", refresh);
      Services.prefs.removeObserver("mailnews.tags.", refresh);
      filterEngine?.killFilter(FILTER);
      if (!removeData) return;
      const server = findServer();
      if (server) {
        MailServices.accounts.removeAccount(MailServices.accounts.findAccountForServer(server), true);
      }
      if (state.listSearch) Services.prefs.clearUserPref(LIST_PREF);
      Services.prefs.clearUserPref(PREF);
    },
  };
}

/* Il pannello dentro una scheda di posta: elenco Account nostro, cartelle come "modo" di folderPane. */
var { FolderUtils } = ChromeUtils.importESModule("resource:///modules/FolderUtils.sys.mjs");
var { GlodaMsgSearcher } = ChromeUtils.importESModule("resource:///modules/gloda/GlodaMsgSearcher.sys.mjs");
var { XULStoreUtils } = ChromeUtils.importESModule("resource:///modules/XULStoreUtils.sys.mjs");
var { FolderTreeProperties } = ChromeUtils.importESModule("resource:///modules/FolderTreeProperties.sys.mjs");
var MODE = "duepannelli";
var FILTER = "duePannelli"; // il nostro filtro nel motore del "Filtro veloce" di Thunderbird
/* Attributi: [nome, filtro di serie da riusare, valore, testo]. */
var ATTRS = [["unread", "unread", true, L("Non letti", "Unread")], ["read", "unread", false, L("Letti", "Read")], ["starred", "starred", true, L("Con stella", "Starred")],
  ["attachment", "attachment", true, L("Con allegati", "With attachments")], ["addrBook", "addrBook", true, L("Da persone in rubrica", "In address book")]];
/* Date: [nome, testo, giorno prima dell'intervallo]. */
var DATES = [["today", L("Oggi", "Today"), d => new Date(d.getFullYear(), d.getMonth(), d.getDate() - 1, 12)],
  ["week", L("Ultimi 7 giorni", "Last 7 days"), d => new Date(d.getFullYear(), d.getMonth(), d.getDate() - 7, 12)],
  ["month", L("Questo mese", "This month"), d => new Date(d.getFullYear(), d.getMonth(), 0, 12)]];
var CLOUD = '<path d="M4 13a3.4 3.4 0 0 1-.4-6.7A4.6 4.6 0 0 1 12.3 6.500 3.300 3.300 0 0 1 12.500 13z"/>';
var ICONS = {
  account: CLOUD,
  group: `<g opacity=".55" transform="translate(-1.500 -2)">${CLOUD}</g><g transform="translate(1.500 1) scale(.92)">${CLOUD}</g>`,
  find: '<path fill="none" stroke="currentColor" stroke-width="1.700" d="M11 11l4 4M12 6.800a5.200 5.200 0 1 1-10.400 0 5.200 5.200 0 0 1 10.400 0z"/>',
  hide: '<path fill="none" stroke="currentColor" stroke-width="1.500" d="M7 2H2v12h5M15 8H6M9 4.500 5.500 8 9 11.500"/>',
  reveal: '<path fill="none" stroke="currentColor" stroke-width="1.500" d="M7 2H2v12h5M5.500 8H15M11.500 4.500 15 8l-3.500 3.500"/>',
  bolt: '<path d="M1 13 6 4l4 4 5-5-5 9-4-4z"/>',
  sliders: '<path fill="none" stroke="currentColor" stroke-width="1.400" d="M0 4h9m4 0h3M0 12h3m4 0h9M13 4a2 2 0 1 1-4 0 2 2 0 0 1 4 0zM7 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0z"/>',
  none: '<path fill="none" stroke="currentColor" stroke-width="1.500" d="M1.500 2.500h13v9h-13zM5 14.500h6M8 12v2"/>',
  rss: '<path fill-rule="evenodd" d="M2 1h12a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H2a1 1 0 0 1-1-1V2a1 1 0 0 1 1-1zm2 9.500a1.500 1.500 0 1 0 .01 0zM4 6.500V8a4.500 4.500 0 0 1 4 4.500h1.500A6 6 0 0 0 4 6.500zM4 3.500V5a7.500 7.500 0 0 1 7.500 7.500H13A9 9 0 0 0 4 3.500z"/>',
};
var CSS_TEXT = `
#dpAccounts, #dpFoldersTitle { flex: none; padding-inline: 8px; }
#dpAccounts { max-height: 50%; overflow-y: auto; padding-bottom: 8px; }
.dp-title { font-size: .92em; opacity: .65; margin: 0; padding: 6px 4px 2px; font-weight: 500; }
#dpList { list-style: none; margin: 0; padding: 0; }
#dpList li { display: flex; align-items: center; height: 26px; border-radius: 4px; padding-inline-end: 8px; }
#dpList li:hover { background: color-mix(in srgb, currentColor 7%, transparent); }
#dpList li[aria-selected=true] { background: color-mix(in srgb, currentColor 15%, transparent); }
#dpList li:focus-visible { outline: 2px solid AccentColor; outline-offset: -2px; }
#dpList li.dp-before { box-shadow: inset 0 2px AccentColor; }
#dpList li.dp-after { box-shadow: inset 0 -2px AccentColor; }
#dpList li.dp-into { outline: 2px solid AccentColor; outline-offset: -2px; }
#dpList li.dp-dragged { opacity: .4; }
#dpFoldersTitle.dp-end { box-shadow: inset 0 2px AccentColor; }
#dpSearch { display: flex; align-items: center; height: 26px; border-radius: 4px; padding-inline: 22px 8px; }
#dpSearch:hover { background: color-mix(in srgb, currentColor 7%, transparent); }
#dpSearch:focus-within { outline: 2px solid AccentColor; outline-offset: -2px; }
#dpSearch svg { width: 16px; height: 16px; flex: none; margin-inline-end: 8px; opacity: .5; }
#dpSearch input { appearance: none; flex: 1; min-width: 0; min-height: 0; height: 24px; margin: 0; padding: 0; border: 0; outline: 0; background: none; color: inherit; font: inherit; }
#dpSearch input::placeholder { color: inherit; opacity: .8; }
#dpFoot { flex: none; margin-top: auto; padding: 4px 8px; }
#dpFoot button { appearance: none; border: 0; border-radius: 4px; background: none; color: inherit; box-sizing: border-box; min-width: 0; min-height: 0; margin: 0; width: 30px; height: 26px; padding: 5px 7px; }
#dpFoot svg { width: 16px; height: 16px; display: block; fill: currentColor; opacity: .6; }
#dpFoot button:hover { background: color-mix(in srgb, currentColor 10%, transparent); }
#dpFoot button[aria-pressed=true] { background: color-mix(in srgb, #33a0f5 22%, transparent); color: #33a0f5; }
#dpFoot button[aria-pressed=true] svg { opacity: 1; }
#dpFoot button:focus-visible { outline: 2px solid AccentColor; outline-offset: 1px; }
:root:has(> #dpFav) { display: flex; flex-direction: column; }
:root:has(> #dpFav) > body { flex: 1; min-height: 0; }
#dpFav { flex: none; display: flex; flex-wrap: wrap; align-items: center; gap: 2px 4px; padding: 2px 8px; font: inherit; user-select: none;
  background: var(--sidebar-background); color: var(--sidebar-color); border-bottom: 1px solid color-mix(in srgb, currentColor 14%, transparent); }
#dpFav button { appearance: none; border: 0; border-radius: 4px; background: none; color: inherit; font: inherit; box-sizing: border-box; min-width: 0; min-height: 0; height: 22px; margin: 0; padding: 0 9px;
  max-width: 220px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
#dpFav button:hover { background: color-mix(in srgb, currentColor 8%, transparent); }
#dpFav button[aria-current=true] { background: color-mix(in srgb, currentColor 16%, transparent); }
#dpFav button:focus-visible { outline: 2px solid AccentColor; outline-offset: -2px; }
#dpFav button.dp-before { box-shadow: inset 2px 0 AccentColor; }
#dpFav button.dp-after { box-shadow: inset -2px 0 AccentColor; }
#dpFav.dp-end { box-shadow: inset 0 -2px AccentColor; }
#dpFav button.dp-dragged { opacity: .4; }
#dpFav #dpHide { display: flex; align-items: center; gap: 6px; margin-inline-end: 8px; }
#dpFav svg { width: 14px; height: 14px; flex: none; }
#dpFav .dp-hint { opacity: .6; }
body.dp-hidden { --folderPaneSplitter-width: 0px !important; }
body.dp-hidden > :is(#folderPane, #folderPaneSplitter) { display: none; }
body.dp-focus.layout-classic { grid-template:
  "folders folderPaneSplitter focus threads" minmax(auto, 1fr)
  "folders folderPaneSplitter focus messagePaneSplitter" min-content
  "folders folderPaneSplitter focus message" minmax(auto, var(--messagePaneSplitter-height))
  / minmax(auto, var(--folderPaneSplitter-width)) min-content 176px minmax(auto, 1fr); }
body.dp-focus.layout-vertical { grid-template:
  "folders folderPaneSplitter focus threads messagePaneSplitter message" auto
  / minmax(auto, var(--folderPaneSplitter-width)) min-content 176px minmax(auto, 1fr) min-content minmax(auto, var(--messagePaneSplitter-width)); }
body.dp-focus.layout-wide { grid-template:
  "folders folderPaneSplitter focus threads" minmax(auto, 1fr)
  "messagePaneSplitter messagePaneSplitter messagePaneSplitter messagePaneSplitter" min-content
  "message message message message" minmax(auto, var(--messagePaneSplitter-height))
  / minmax(auto, var(--folderPaneSplitter-width)) min-content 176px minmax(auto, 1fr); }
body.dp-focus.account-central { grid-template:
  "folders folderPaneSplitter focus account-central" auto
  / minmax(auto, var(--folderPaneSplitter-width)) min-content 176px minmax(auto, 1fr); }
#dpFocus { grid-area: focus; box-sizing: border-box; min-height: 0; overflow: hidden auto; padding: 4px 8px 12px; user-select: none;
  background: var(--sidebar-background); color: var(--sidebar-color); border-inline-end: 1px solid color-mix(in srgb, currentColor 14%, transparent); }
body:not(.dp-focus) > #dpFocus { display: none; }
#dpFocus header { display: flex; align-items: center; margin-top: 10px; }
#dpFocus > header:first-child { margin-top: 0; }
#dpFocus header h2 { flex: 1; }
#dpFocus button { appearance: none; border: 0; border-radius: 4px; background: none; color: inherit; font: inherit; box-sizing: border-box; min-width: 0; min-height: 0; margin: 0; }
#dpFocus header button { width: 22px; height: 22px; padding: 0; opacity: .7; }
#dpFocus .dp-f { display: block; width: 100%; height: 26px; padding: 0 8px 0 14px; text-align: start; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: color-mix(in srgb, var(--dp-tag, currentColor) 72%, var(--sidebar-color)); }
#dpFocus button:hover { background: color-mix(in srgb, currentColor 9%, transparent); }
#dpFocus .dp-all { font-style: italic; }
#dpFocus .dp-f[aria-pressed=true]:not(.dp-all) { background: color-mix(in srgb, var(--dp-tag, #33a0f5) 30%, transparent); color: inherit; font-weight: 600; }
#dpFocus button:focus-visible { outline: 2px solid AccentColor; outline-offset: -2px; }
#dpFocus .dp-before { box-shadow: inset 0 2px AccentColor; }
#dpFocus .dp-after { box-shadow: inset 0 -2px AccentColor; }
#dpFocus .dp-into { outline: 2px solid AccentColor; outline-offset: -2px; border-radius: 4px; }
#dpFocus .dp-hint { display: block; padding: 2px 8px 2px 14px; opacity: .6; font-size: .92em; }
#dpList .dp-twisty { width: 22px; flex: none; text-align: center; font-size: 9px; opacity: .6; }
#dpList svg { width: 16px; height: 16px; flex: none; margin-inline-end: 8px; fill: currentColor; opacity: .5; }
#dpList .dp-kid { padding-inline-start: 14px; }
#dpList .dp-name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
#dpList .dp-badge { background: color-mix(in srgb, currentColor 16%, transparent); border-radius: 3px; padding: 0 6px; font-size: .9em; line-height: 17px; }
`;

/* Icone delle cartelle nello stile di Postbox, ridisegnate: [colore, forma]. */
var GREY = "#9aa3ad";
var FOLDER_ICONS = {
  inbox: ["#ff9326", '<path fill-rule="evenodd" d="M2 1h12l1 1v12l-1 1H2l-1-1V2zm1 2v6h2.500l1 2h3l1-2H13V3z"/>'],
  archive: ["#f238b5", '<path fill-rule="evenodd" d="M1 2h14v3H1zm1 4h12v8H2zm4 2v1.500h4V8z"/>'],
  drafts: ["#1e96f0", '<path d="M1 15l1-4.500L10 2.500 13.500 6 5.500 14zM11 1.500l1-1L15.500 4l-1 1z"/>'],
  templates: ["#1fd08a", '<path fill-rule="evenodd" d="M2 1h8l4 4v10H2zm3 5v1.300h6V6zm0 2.600v1.300h6V8.600zm0 2.600v1.300h4v-1.300z"/>'],
  sent: ["#1e96f0", '<path d="M15.500.5 0 8l4 2zM15.500.5 5 11v4.500l2.500-3L12 15z"/>'],
  junk: ["#fdc400", '<path fill-rule="evenodd" d="M8 1a7 7 0 1 0 .01 0zM7 4h2l-.3 5H7.300zm0 6h2v2H7z"/>'],
  trash: ["#ff5b45", '<path fill-rule="evenodd" d="M6 0h4v1.500h5V4H1V1.500h5zM2 5h12l-1 11H3zm3 2v7h1.200V7zm2.400 0v7h1.200V7zm2.400 0v7H11V7z"/>'],
  outbox: ["#1e96f0", '<path fill-rule="evenodd" d="M2 1h12l1 1v12l-1 1H2l-1-1V2zm6 2L4.500 6.500h2.300V10h2.400V6.500h2.300zM3 9v4h10V9h-1.500v2.500h-7V9z"/>'],
  virtual: [GREY, '<path fill="none" stroke="black" stroke-width="1.700" d="M11 11l4 4M12 6.800a5.200 5.200 0 1 1-10.400 0 5.200 5.200 0 0 1 10.400 0z"/>'],
};
var PLAIN_FOLDER = '<path d="M1 3h5l1.500 2H15v9H1z"/>';
/** La forma fa da maschera e il colore resta quello di Thunderbird: valgono anche i colori scelti nelle Proprieta'. */
function folderIconRules() {
  const url = shape => `url("data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">${shape}</svg>`)}")`;
  const rule = (which, color, shape) => `#folderTree li${which}:not([data-is-busy="true"], [data-has-error="true"]) > .container > .icon:not([style*="content"]) {
    content: ${url("")}; mask: ${url(shape)} center / 16px no-repeat; --icon-color: ${color};
    background: linear-gradient(color-mix(in srgb, var(--icon-color), white 14%), var(--icon-color));
  }`;
  return [
    rule(":not([data-server-type], [data-folder-type], [data-tag-key])", GREY, PLAIN_FOLDER),
    ...Object.entries(FOLDER_ICONS).map(([type, [color, shape]]) =>
      rule(`[data-folder-type="${type}"]`, type == "inbox" ? `var(--account-color, ${color})` : color, shape)),
    rule("[data-server-type]", GREY, CLOUD),
    rule('[data-server-type="none"]', GREY, ICONS.none.replaceAll("currentColor", "black")),
    rule('[data-server-type="rss"]', GREY, ICONS.rss),
    "#folderTree .unread-count { border-radius: 3px; }",
  ].join("\n");
}

function createPane(win, model) {
  const doc = win.document;
  const { folderPane, folderTree } = win;
  const { F, SPECIAL, state } = model;
  const stockModes = XULStoreUtils.getValue("messenger", "folderTree", "mode");
  const stockDisplayFolder = win.displayFolder;
  const sheet = "data:text/css;charset=utf-8," + encodeURIComponent(CSS_TEXT + folderIconRules());
  let sel = null;
  let mode = null;
  let shown = ""; // cartella aperta e versione delle sue fonti
  const undo = [];

  const el = (tag, props = {}, ...kids) => {
    const node = doc.createElement(tag);
    Object.assign(node, props);
    node.append(...kids);
    return node;
  };
  const icon = name => {
    const xml = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">${ICONS[name]}</svg>`;
    return doc.importNode(new win.DOMParser().parseFromString(xml, "image/svg+xml").documentElement, true);
  };

  // ---- Cartelle -----------------------------------------------------------
  const subs = folder => folderPane._getSubFolders(folder).sort(FolderUtils.compareFolders);
  const treeOf = folder => subs(folder).map(f => ({ folder: f, children: treeOf(f) }));
  /** Cartelle personali: salta quelle speciali, ma recupera cio' che sta dentro Inbox. */
  const personal = folder => subs(folder).flatMap(f => {
    if (f.flags & F.Inbox) return personal(f);
    return f.flags & SPECIAL ? [] : [{ folder: f, children: treeOf(f) }];
  });
  const nodesFor = id => {
    if (!model.group(id)) {
      const account = model.byKey(id);
      return account ? treeOf(account.incomingServer.rootFolder) : [];
    }
    const out = model.groupFolders(id).map(x => ({ ...x, children: [] }));
    for (const { incomingServer } of model.members(id)) {
      const children = personal(incomingServer.rootFolder);
      // Il contatore dell'account conta solo le cartelle personali: Inbox e' gia' unificata sopra.
      const flat = nodes => nodes.flatMap(n => [n.folder, ...flat(n.children)]);
      if (children.length) out.push({ folder: incomingServer.rootFolder, server: incomingServer, children, sources: flat(children) });
    }
    return out;
  };

  /** Con il filtro attivo tiene le cartelle con posta non letta, chi le contiene e quella da non far sparire. */
  const visible = (nodes, uri) => !state.unreadOnly ? nodes : nodes.flatMap(n => {
    const children = visible(n.children, uri);
    const own = n.server ? false : n.sources ? n.sources.some(model.hasUnread) : model.hasUnread(n.folder);
    return own || children.length || n.folder.URI == uri ? [{ ...n, children }] : [];
  });

  /** Allinea la lista riusando le righe esistenti: chi legge un messaggio non perde la selezione. */
  function reconcile(list, nodes) {
    const old = new Map([...list.children].map(row => [row.uri, row]));
    nodes.forEach((node, i) => {
      let row = old.get(node.folder.URI);
      old.delete(node.folder.URI);
      if (!row) {
        row = node.server ? folderPane._createServerRow(MODE, node.server) : folderPane._createFolderRow(MODE, node.folder);
        if (node.sources) {
          // Il contatore di una cartella virtuale mai aperta non e' affidabile: sommiamo le fonti.
          row.updateUnreadMessageCount = function () {
            const open = this.dataset.serverType && !this.classList.contains("collapsed");
            this.unreadCount = open ? 0 : this.dpSources.reduce((n, f) => n + Math.max(0, f.getNumUnread(false)), 0);
          };
        }
      }
      if (list.children[i] != row) list.insertBefore(row, list.children[i] ?? null);
      if (node.sources) {
        row.dpSources = node.sources;
        row.updateUnreadMessageCount();
      }
      reconcile(row.childList, node.children);
    });
    old.forEach(row => row.remove());
  }

  function selectRow(row) {
    if (!row) return;
    folderTree.updateSelection(row);
    // L'albero toglie "selected" alle righe appena aggiunte, in un microtask: la rimettiamo dopo.
    win.queueMicrotask(() => win.queueMicrotask(() => {
      if (folderTree.selectedRow == row) {
        row.classList.add("selected");
        row.setAttribute("aria-selected", "true");
      }
    }));
  }

  // ---- Account ------------------------------------------------------------
  const list = el("ul", { id: "dpList" });
  list.setAttribute("role", "listbox");
  const accountsTitle = el("h2", { className: "dp-title" });
  const box = el("div", { id: "dpAccounts" }, accountsTitle, list);
  const searchInput = el("input", { type: "text", placeholder: L("Cerca in tutte le cartelle", "Search all folders") });
  searchInput.setAttribute("aria-label", searchInput.placeholder);
  const searchRow = el("label", { id: "dpSearch" }, icon("find"), searchInput);
  if (Services.prefs.getBoolPref("mailnews.database.global.indexer.enabled", true)) box.append(searchRow);
  searchInput.addEventListener("input", () => searchInput.setCustomValidity(""));
  searchInput.addEventListener("keydown", event => {
    event.stopPropagation(); // le lettere non devono arrivare alle scorciatoie di Thunderbird
    if (event.key == "Escape") searchInput.value = "";
    if (event.key != "Enter" || event.isComposing) return;
    event.preventDefault();
    const text = searchInput.value.trim();
    if (!text) return;
    const searcher = new GlodaMsgSearcher(null, text);
    // L'indice ignora le parole sotto le tre lettere: senza altro da cercare non risponderebbe.
    if (!searcher.fulltextTerms.some(t => t.length >= 3 || t.charCodeAt(0) >= 0x2000)) {
      searchInput.setCustomValidity(L("Scrivi almeno tre lettere.", "Type at least three letters."));
      searchInput.reportValidity();
      return;
    }
    searchInput.value = "";
    win.top.document.getElementById("tabmail").openTab("glodaTableList", { searcher });
  });
  const title = el("h2", { id: "dpFoldersTitle", className: "dp-title" });
  const bolt = el("button", { id: "dpBolt", type: "button", title: L("Mostra solo account e cartelle con posta non letta", "Show only accounts and folders with unread mail") }, icon("bolt"));
  bolt.setAttribute("aria-label", bolt.title);
  const foot = el("div", { id: "dpFoot" }, bolt);
  bolt.addEventListener("click", () => {
    state.unreadOnly = !state.unreadOnly;
    model.save();
    model.panes.forEach(p => p.refresh());
  });

  // ---- Cursori: la colonna dei filtri -------------------------------------
  const quick = win.quickFilterBar;
  const hasFilters = !!(model.hasFilters && quick?.updateSearch && quick.onFolderChanged && quick.filterer?.setFilterValue);
  const column = el("div", { id: "dpFocus" });
  column.setAttribute("role", "group");
  column.setAttribute("aria-label", L("Filtri dei messaggi", "Message filters"));
  const sliders = el("button", { id: "dpSliders", type: "button", title: L("Filtri dei messaggi", "Message filters") }, icon("sliders"));
  sliders.setAttribute("aria-label", sliders.title);
  sliders.setAttribute("aria-controls", column.id);
  // Se Thunderbird cambia il suo motore spariscono i cursori, non tutta la barra.
  if (hasFilters) foot.append(sliders);
  const noFocus = () => ({ attrs: [], tags: [], contacts: [], date: null });
  let focus = noFocus(); // i filtri accesi in questa scheda
  let focusDrawn = "";
  let contactHint = "";
  let draggedContact = null;
  const focused = () => !!(focus.attrs.length || focus.tags.length || focus.contacts.length || focus.date);
  function applyFocus() {
    quick.filterer.setFilterValue(FILTER, focused() ? focus : null, true);
    quick.updateSearch();
    drawFocus();
  }
  /** Un clic sceglie solo quel filtro (o lo spegne); con Cmd si aggiunge agli altri. */
  function pick(kind, id, add) {
    const has = kind == "date" ? focus.date == id : focus[kind].includes(id);
    const alone = has && focus.attrs.length + focus.tags.length + focus.contacts.length + !!focus.date == 1;
    if (!add) focus = noFocus();
    if (kind == "date") focus.date = add ? (has ? null : id) : alone ? null : id;
    else if (add && has) focus[kind] = focus[kind].filter(x => x != id);
    else if (!alone) {
      const opposite = { read: "unread", unread: "read" }[id];
      focus[kind] = [...focus[kind].filter(x => kind != "attrs" || x != opposite), id];
    }
    applyFocus();
  }
  function toggleColumn() {
    state.filters = !state.filters;
    model.save();
    model.panes.forEach(p => p.refresh());
  }
  function drawFocus() {
    if (!hasFilters || draggedContact) return;
    doc.body.classList.toggle("dp-focus", !!state.filters);
    sliders.setAttribute("aria-pressed", !!state.filters);
    const contacts = state.contacts ?? [];
    const known = focus.contacts.filter(id => contacts.some(c => c.emails[0] == id));
    const gone = known.length != focus.contacts.length;
    // A colonna chiusa nessun filtro resta acceso di nascosto.
    if (gone || !state.filters && focused()) {
      focus = state.filters ? { ...focus, contacts: known } : noFocus();
      return void applyFocus();
    }
    const tags = MailServices.tags.getAllTags().map(t => [t.key, t.tag, t.color]);
    const now = JSON.stringify([focus, tags, contacts, contactHint]);
    if (now == focusDrawn) return;
    focusDrawn = now;
    const active = column.contains(doc.activeElement) ? doc.activeElement.dataset.dpF : null;
    const head = (text, ...buttons) => el("header", {}, el("h2", { className: "dp-title", textContent: text }), ...buttons);
    const small = (id, text, label) => {
      const b = el("button", { type: "button", textContent: text, title: label });
      b.setAttribute("aria-label", label);
      b.dataset.dpF = id;
      return b;
    };
    const line = (kind, id, text, on) => {
      const b = el("button", { type: "button", className: "dp-f", textContent: text, title: `${text}\n${ADD_KEY}+${COMBINE}` });
      b.dataset.dpF = `${kind}:${id}`;
      b.setAttribute("aria-pressed", on);
      return b;
    };
    const all = line("all", "", L("Tutti", "All"), !focused());
    all.classList.add("dp-all");
    all.title = L("Toglie ogni filtro", "Clear all filters");
    const tagLines = tags.map(([key, tag, color]) => {
      const b = line("tags", key, tag, focus.tags.includes(key));
      if (color) b.style.setProperty("--dp-tag", color);
      return b;
    });
    const people = contacts.map(c => {
      const b = line("contacts", c.emails[0], c.name, focus.contacts.includes(c.emails[0]));
      b.title = `${c.emails.join("\n")}\n${ADD_KEY}+${COMBINE}`;
      b.draggable = true;
      return b;
    });
    const hint = contactHint || (people.length ? "" : L("Trascina qui un messaggio, oppure sceglilo e premi +", "Drag a message here, or select one and press +"));
    const box = el("div", { id: "dpContacts" }, head(L("Contatti preferiti", "Favorite contacts"), small("add", "+", L("Aggiungi il mittente del messaggio scelto", "Add the sender of the selected message"))), ...people);
    if (hint) box.append(el("span", { className: "dp-hint", textContent: hint }));
    column.replaceChildren(
      head(L("Attributi", "Attributes"), small("close", "✕", L("Chiudi i filtri", "Close filters"))), all, ...ATTRS.map(([id, , , text]) => line("attrs", id, text, focus.attrs.includes(id))),
      ...(tagLines.length ? [head(L("Etichette", "Tags")), ...tagLines] : []),
      box,
      head(L("Data", "Date")), ...DATES.map(([id, text]) => line("date", id, text, focus.date == id)));
    if (active) [...column.querySelectorAll("button")].find(b => b.dataset.dpF == active)?.focus();
  }
  function onColumnClick(event) {
    const id = event.target.closest("button")?.dataset.dpF;
    if (!id) return;
    contactHint = "";
    if (id == "close") return void toggleColumn();
    if (id == "add") {
      const chosen = win.gDBView?.selection?.count ? win.gDBView.getSelectedMsgHdrs() : [];
      if (!chosen.length) contactHint = L("Prima scegli un messaggio nella lista", "Select a message in the list first");
      chosen.forEach(model.addContact);
      return void drawFocus();
    }
    const i = id.indexOf(":");
    const kind = id.slice(0, i);
    if (kind == "all") {
      focus = noFocus();
      applyFocus();
    } else {
      pick(kind, id.slice(i + 1), event.metaKey || event.ctrlKey);
    }
  }
  const contactOf = event => event.target.closest?.('[data-dp-f^="contacts:"]');
  const contactId = node => node.dataset.dpF.slice("contacts:".length);
  function onColumnMenu(event) {
    const node = contactOf(event);
    if (!node) return;
    event.preventDefault();
    const contact = state.contacts.find(c => c.emails[0] == contactId(node));
    popup.replaceChildren(
      menuItem(L("Tutti i suoi messaggi, in ogni cartella", "All their messages, in every folder"), () => findAll(contact)),
      menuItem(L("Rinomina…", "Rename…"), () => {
        const name = ask(L("Nome da mostrare:", "Display name:"), contact.name);
        if (!name) return;
        contact.name = name;
        model.save();
        model.refresh();
      }),
      menuItem(L("Togli dai contatti preferiti", "Remove from favorite contacts"), () => {
        state.contacts = state.contacts.filter(c => c != contact);
        model.save();
        model.refresh();
      }));
    popup.openPopupAtScreen(event.screenX, event.screenY, true);
  }
  /** Dall'indice di ricerca di Thunderbird: i suoi messaggi tra i mille piu' recenti scambiati con la persona, in una scheda. */
  function findAll({ name, emails }) {
    const { Gloda } = ChromeUtils.importESModule("resource:///modules/gloda/GlodaPublic.sys.mjs");
    const { GlodaConstants } = ChromeUtils.importESModule("resource:///modules/gloda/GlodaConstants.sys.mjs");
    const run = (query, done) => query.getCollection({
      onItemsAdded() {}, onItemsModified() {}, onItemsRemoved() {},
      onQueryCompleted: found => done(found.items),
    });
    const open = items => win.top.document.getElementById("tabmail").openTab("glodaTableList", { items, title: name });
    const people = Gloda.newQuery(GlodaConstants.NOUN_IDENTITY);
    people.kind("email");
    people.value(...emails);
    run(people, found => {
      if (!found.length) return void open([]);
      const messages = Gloda.newQuery(GlodaConstants.NOUN_MESSAGE);
      messages.involves(...found); // l'indice non cerca per solo mittente: si sceglie dopo
      messages.orderBy("-date");
      messages.limit(1000);
      const ids = found.map(x => x.id);
      run(messages, items => open(items.filter(m => ids.includes(m.from?.id))));
    });
  }
  const clearColumn = () => { for (const n of column.querySelectorAll(".dp-before, .dp-after, .dp-into")) n.classList.remove("dp-before", "dp-after", "dp-into"); };
  function contactPlace(event) {
    const node = contactOf(event);
    if (!node) return null;
    const rect = node.getBoundingClientRect();
    return { node, where: event.clientY < rect.top + rect.height / 2 ? "before" : "after" };
  }
  function onColumnDragStart(event) {
    const node = contactOf(event);
    if (!node) return;
    draggedContact = contactId(node);
    event.dataTransfer.setData("application/x-due-pannelli-contatto", draggedContact);
    event.dataTransfer.effectAllowed = "move";
  }
  function onColumnDragOver(event) {
    clearColumn();
    if (draggedContact) {
      const place = contactPlace(event);
      if (!place) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      place.node.classList.add(`dp-${place.where}`);
    } else if (event.dataTransfer.types.includes("text/x-moz-message") && event.target.closest?.("#dpContacts")) {
      event.preventDefault();
      event.dataTransfer.dropEffect = "copy"; // il messaggio resta dov'e'
      column.querySelector("#dpContacts").classList.add("dp-into");
    }
  }
  function onColumnDrop(event) {
    const id = draggedContact;
    const place = id && contactPlace(event);
    draggedContact = null;
    clearColumn();
    if (id) {
      event.preventDefault();
      if (place && contactId(place.node) != id) model.moveContact(id, contactId(place.node), place.where);
      return;
    }
    const data = event.dataTransfer;
    if (!data.types.includes("text/x-moz-message") || !event.target.closest?.("#dpContacts")) return;
    event.preventDefault();
    for (let i = 0; i < data.mozItemCount; i++) {
      const uri = data.mozGetDataAt("text/x-moz-message", i);
      model.addContact(MailServices.messageServiceFromURI(uri).messageURIToMsgHdr(uri));
    }
  }

  let dragged = null; // id  let dragged = null; // id della riga che si sta trascinando
  function drawAccounts() {
    if (dragged) return; // ridisegnare toglierebbe la riga da sotto il mouse: si fa alla fine
    const focused = doc.activeElement?.dataset?.dpId;
    const only = state.unreadOnly;
    bolt.setAttribute("aria-pressed", !!only);
    accountsTitle.textContent = only ? L("Account con posta non letta", "Accounts with unread mail") : L("Account", "Accounts");
    title.textContent = only ? L("Cartelle con posta non letta", "Folders with unread mail") : L("Cartelle", "Folders");
    // La voce scelta resta sempre: non deve sparire mentre si legge.
    const keep = id => !only || id == sel || model.anyUnread(id);
    const row = (id, name, kind, kid, open) => {
      const li = el("li", { tabIndex: 0, title: name, draggable: true },
        el("span", { className: "dp-twisty", textContent: open === undefined ? "" : open ? "▼" : "▶" }),
        icon(kind), el("span", { className: "dp-name", textContent: name }));
      li.dataset.dpId = id;
      li.classList.toggle("dp-kid", !!kid);
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", id == sel);
      const n = open ? 0 : model.unread(id); // gruppo aperto: contano le righe sotto
      if (n) li.append(el("span", { className: "dp-badge", textContent: n }));
      return li;
    };
    const account = (key, kid) => {
      const { incomingServer: s } = model.byKey(key);
      return row(key, s.prettyName, ICONS[s.type] ? s.type : "account", kid);
    };
    const rows = [];
    for (const item of model.items()) {
      if (typeof item == "string") {
        if (keep(item)) rows.push(account(item));
        continue;
      }
      const kids = item.open ? model.members(item.id).filter(a => keep(a.key)) : [];
      if (!keep(item.id) && !kids.length && !item.accounts.includes(sel)) continue;
      rows.push(row(item.id, item.name, "group", false, item.open));
      rows.push(...kids.map(a => account(a.key, true)));
    }
    list.replaceChildren(...rows);
    if (focused) list.querySelector(`[data-dp-id="${focused}"]`)?.focus();
  }

  // ---- Preferiti e Nascondi ----------------------------------------------
  const splitter = win.paneLayout.folderPaneSplitter;
  const bar = el("div", { id: "dpFav" });
  bar.setAttribute("role", "toolbar");
  bar.setAttribute("aria-label", L("Preferiti", "Favorites"));
  let draggedFav = null;
  /** Nome, contatore e destinazione di un preferito. */
  function favorite(id) {
    if (!id.includes("://")) {
      return { id, owner: id, name: model.group(id)?.name ?? model.byKey(id).incomingServer.prettyName, unread: model.unread(id) };
    }
    const folder = MailServices.folderLookup.getFolderForURL(id);
    const owner = folder && model.ownerOf(folder);
    if (!owner) return null;
    const from = folder.server.hidden ? model.groupFolders(owner).find(x => x.folder.URI == id)?.sources ?? [] : [folder];
    return { id, owner, uri: id, name: folder.localizedName, place: model.group(owner)?.name ?? folder.server.prettyName,
      unread: from.reduce((n, f) => n + Math.max(0, f.getNumUnread(false)), 0) };
  }
  function drawBar() {
    if (draggedFav) return;
    const closed = !!state.hidden || splitter.isCollapsed;
    doc.body.classList.toggle("dp-hidden", !!state.hidden);
    const focused = bar.contains(doc.activeElement) ? doc.activeElement.dataset.dpFav ?? "" : null;
    const hide = el("button", { id: "dpHide", type: "button", title: closed ? L("Mostra la barra laterale", "Show the sidebar") : L("Nascondi la barra laterale", "Hide the sidebar") },
      icon(closed ? "reveal" : "hide"), closed ? L("Mostra", "Show") : L("Nascondi", "Hide"));
    hide.dataset.dpFav = "";
    hide.setAttribute("aria-expanded", !closed);
    const items = model.favorites().map(favorite).filter(Boolean);
    const open = folderTree.selectedRow?.uri;
    const exact = items.some(x => x.uri && x.uri == open); // la cartella vince sul suo account
    const buttons = items.map(({ id, name, place, uri, unread }) => {
      const twin = uri && items.some(x => x.id != id && x.name == name);
      const label = twin ? `${name} – ${place}` : name;
      const b = el("button", { type: "button", draggable: true, title: place ? `${place} › ${name}` : name, textContent: unread ? `${label} (${unread})` : label });
      b.dataset.dpFav = id;
      b.setAttribute("aria-current", uri ? uri == open : !exact && id == sel);
      return b;
    });
    if (!buttons.length) buttons.push(el("span", { className: "dp-hint", textContent: L("Trascina qui cartelle, account o gruppi", "Drag folders, accounts or groups here") }));
    bar.replaceChildren(hide, ...buttons);
    if (focused !== null) [...bar.children].find(b => b.dataset.dpFav === focused)?.focus();
  }
  function toggleSidebar() {
    const closed = state.hidden || splitter.isCollapsed;
    state.hidden = !closed;
    if (closed) splitter.isCollapsed = false;
    model.save();
    model.panes.forEach(p => p.refresh());
  }
  /** Il comando di Thunderbird "Pannello cartelle", usato mentre la barra e' nascosta da noi, la riapre. */
  function onSplitter() {
    if (state.hidden && splitter.isCollapsed) toggleSidebar();
    else drawBar();
  }
  function onBarClick(event) {
    const id = event.target.closest("button")?.dataset.dpFav;
    if (id === undefined) return;
    if (!id) return void toggleSidebar();
    const { owner, uri } = favorite(id);
    show(owner, uri);
  }
  const draggedFolder = event => event.dataTransfer.types.includes("text/x-moz-folder");
  const clearBar = () => { for (const node of [bar, ...bar.children]) node.classList.remove("dp-before", "dp-after", "dp-end", "dp-dragged"); };
  function barPlace(event) {
    const b = event.target.closest?.("button:not(#dpHide)");
    if (!b) return { node: bar, id: null, where: "end" };
    const rect = b.getBoundingClientRect();
    const after = (event.clientX > rect.left + rect.width / 2) != (doc.dir == "rtl");
    return { node: b, id: b.dataset.dpFav, where: after ? "after" : "before" };
  }
  function onBarDragStart(event) {
    const b = event.target.closest?.("button:not(#dpHide)");
    if (!b) return;
    draggedFav = b.dataset.dpFav;
    event.dataTransfer.setData("application/x-due-pannelli-preferito", draggedFav);
    event.dataTransfer.effectAllowed = "move";
    b.classList.add("dp-dragged");
  }
  function onBarDragOver(event) {
    if (!dragged && !draggedFav && !draggedFolder(event)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    const place = barPlace(event);
    for (const node of [bar, ...bar.children]) node.classList.remove("dp-before", "dp-after", "dp-end");
    place.node.classList.add(`dp-${place.where}`);
  }
  function onBarDrop(event) {
    const { id, where } = barPlace(event);
    const data = event.dataTransfer;
    let ids = [dragged ?? draggedFav];
    if (!ids[0]) {
      if (!draggedFolder(event)) return;
      ids = Array.from({ length: data.mozItemCount }, (_, i) => data.mozGetDataAt("text/x-moz-folder", i).QueryInterface(Ci.nsIMsgFolder).URI);
    }
    event.preventDefault();
    draggedFav = null;
    clearBar();
    if (where == "after") ids.reverse();
    ids.forEach(x => model.addFavorite(x, id, where));
  }
  function onBarDragEnd() {
    draggedFav = null;
    clearBar();
    drawBar();
  }
  function onBarMenu(event) {
    const id = event.target.closest("button:not(#dpHide)")?.dataset.dpFav;
    if (!id) return;
    event.preventDefault();
    popup.replaceChildren(menuItem(L("Togli dai preferiti", "Remove from favorites"), () => model.removeFavorite(id)));
    popup.openPopupAtScreen(event.screenX, event.screenY, true);
  }

  /** Mostra un account o un gruppo. Con uri seleziona quella cartella, altrimenti Inbox. */
  function show(id, uri) {
    sel = id;
    state.sel = id;
    drawAccounts();
    const nodes = nodesFor(id);
    let part = visible(nodes, uri);
    if (!part.length) {
      const inbox = nodes.find(n => n.folder.getFlag(F.Inbox)) ?? nodes[0];
      part = visible(nodes, inbox?.folder.URI); // tutto letto: resta almeno Inbox
    }
    reconcile(mode.containerList, part);
    const rows = [...mode.containerList.querySelectorAll("li")];
    // Nessun account ha cartelle, eppure sul disco ci sono: Thunderbird e' cambiato sotto di noi.
    if (!rows.length && model.accounts().some(a => a.incomingServer.rootFolder.hasSubFolders) &&
        model.accounts().every(a => !nodesFor(a.key).length)) {
      throw new Error("nessuna cartella da mostrare");
    }
    const isInbox = r => MailServices.folderLookup.getFolderForURL(r.uri)?.getFlag(F.Inbox);
    selectRow(rows.find(r => r.uri == uri) ?? rows.find(isInbox) ?? rows[0]);
    reopenIfChanged();
    drawBar();
    drawFocus();
    model.save();
  }

  function refresh() {
    if (!sel || !(model.group(sel) || model.byKey(sel))) {
      const first = model.accounts()[0]?.key;
      if (first) show(first);
      return;
    }
    drawAccounts();
    reconcile(mode.containerList, visible(nodesFor(sel), folderTree.selectedRow?.uri));
    reopenIfChanged();
    drawBar();
    drawFocus();
  }

  /** Se cambiano i membri del gruppo, la vista gia' aperta va ricaricata: la riga scelta e' la stessa. */
  function reopenIfChanged() {
    const uri = folderTree.selectedRow?.uri;
    const now = `${uri}#${model.scopes.get(uri) ?? 0}`;
    const stale = shown != now && shown.startsWith(`${uri}#`);
    shown = now;
    if (stale) folderPane._onSelect();
  }

  // ---- Menu contestuale ---------------------------------------------------
  const popup = doc.createXULElement("menupopup");
  popup.id = "dpContext";
  const ask = (text, value = "") => {
    const out = { value };
    return Services.prompt.prompt(win.top, L("Gruppo di account", "Account group"), text, out, null, {}) ? out.value.trim() : "";
  };
  const menuItem = (label, run) => {
    const m = doc.createXULElement("menuitem");
    m.setAttribute("label", label);
    m.addEventListener("command", run);
    return m;
  };
  function openMenu(event) {
    const id = event.target.closest("[data-dp-id]")?.dataset.dpId;
    if (!id) return;
    event.preventDefault();
    const item = menuItem;
    const g = model.group(id);
    if (g) {
      popup.replaceChildren(
        item(L("Rinomina gruppo…", "Rename group…"), () => { const n = ask(L("Nuovo nome:", "New name:"), g.name); if (n) model.renameGroup(id, n); }),
        item(L("Elimina gruppo (gli account restano)", "Delete group (accounts are kept)"), () => model.deleteGroup(id)));
    } else {
      const current = state.groups.find(x => x.accounts.includes(id));
      popup.replaceChildren(
        ...state.groups.filter(x => x != current).map(x => item(L(`Sposta in "${x.name}"`, `Move to "${x.name}"`), () => model.assign(id, x.id))),
        item(L("Nuovo gruppo con questo account…", "New group with this account…"), () => { const n = ask(L("Nome del gruppo:", "Group name:")); if (n) model.addGroup(n, id); }),
        ...(current ? [item(L(`Togli da "${current.name}"`, `Remove from "${current.name}"`), () => model.assign(id, null))] : []));
    }
    popup.append(doc.createXULElement("menuseparator"), model.favorites().includes(id)
      ? item(L("Togli dai preferiti", "Remove from favorites"), () => model.removeFavorite(id))
      : item(L("Aggiungi ai preferiti", "Add to favorites"), () => model.addFavorite(id)));
    popup.openPopupAtScreen(event.screenX, event.screenY, true);
  }

  function onClick(event) {
    const id = event.target.closest("[data-dp-id]")?.dataset.dpId;
    if (!id || event.button) return;
    const g = model.group(id);
    if (g && event.target.closest(".dp-twisty")) {
      g.open = !g.open;
      model.save();
      model.panes.forEach(p => p.refresh());
    } else {
      guard(() => show(id));
    }
  }
  function onKey(event) {
    const li = event.target.closest("[data-dp-id]");
    const next = { ArrowDown: li?.nextElementSibling, ArrowUp: li?.previousElementSibling }[event.key];
    if (next) next.focus();
    else if (li && (event.key == "Enter" || event.key == " ")) guard(() => show(li.dataset.dpId));
    else return;
    event.preventDefault();
  }

  // ---- Riordino col mouse -------------------------------------------------
  const DRAG_TYPE = "application/x-due-pannelli";
  const clearMarks = () => {
    for (const node of [...list.children, title]) node.classList.remove("dp-before", "dp-after", "dp-into", "dp-end");
  };
  /** Dove finirebbe la riga trascinata: {node, id, where}, oppure null se non cambia nulla. */
  function dropPlace(event) {
    let li = event.target.closest?.("#dpList li");
    if (!li) return title.contains(event.target) || searchRow.contains(event.target) || event.target == box ? { node: title, id: null, where: "end" } : null;
    let id = li.dataset.dpId;
    const rect = li.getBoundingClientRect();
    const y = (event.clientY - rect.top) / rect.height;
    if (model.group(dragged)) {
      // Un gruppo non entra in un altro: sulle righe di un gruppo aperto vale il gruppo intero.
      const over = model.group(id) ?? state.groups.find(g => g.accounts.includes(id));
      if (over) {
        id = over.id;
        const block = [...list.children].filter(n => n.dataset.dpId == id || over.open && over.accounts.includes(n.dataset.dpId));
        const top = block[0].getBoundingClientRect().top;
        const before = event.clientY < (top + block.at(-1).getBoundingClientRect().bottom) / 2;
        return id == dragged ? null : { node: before ? block[0] : block.at(-1), id, where: before ? "before" : "after" };
      }
    } else if (model.group(id)) {
      const g = model.group(id);
      if (y < .25) return { node: li, id, where: "before" };
      if (y > .75 && !(g.open && g.accounts.length)) return { node: li, id, where: "after" };
      return g.accounts.includes(dragged) ? null : { node: li, id, where: "into" };
    }
    return id == dragged ? null : { node: li, id, where: y < .5 ? "before" : "after" };
  }
  function onDragStart(event) {
    const li = event.target.closest?.("[data-dp-id]");
    if (!li) return;
    dragged = li.dataset.dpId;
    event.dataTransfer.setData(DRAG_TYPE, dragged);
    event.dataTransfer.effectAllowed = "move";
    li.classList.add("dp-dragged");
  }
  function onDragOver(event) {
    if (!dragged) return;
    clearMarks();
    const place = dropPlace(event);
    if (!place) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    place.node.classList.add(`dp-${place.where}`);
  }
  function onDrop(event) {
    if (!dragged) return;
    event.preventDefault();
    const id = dragged;
    const place = dropPlace(event);
    endDrag();
    if (place) model.move(id, place.id, place.where);
  }
  function endDrag() {
    if (!dragged) return;
    dragged = null;
    clearMarks();
    clearBar();
    drawAccounts();
  }

  // ---- Aggancio e sgancio -------------------------------------------------
  function destroy() {
    while (undo.length) {
      try { undo.pop()(); } catch (ex) { console.error(ex); }
    }
  }

  /** Se qualcosa si rompe a barra gia' visibile, meglio quella di serie che una bloccata. */
  function guard(run) {
    try {
      run();
      return true;
    } catch (ex) {
      console.error("Barra a due pannelli: guasto, torna la barra di serie.", ex);
      destroy();
      return false;
    }
  }

  try {
    // gFolder arriva dopo: fino ad allora la cartella richiesta e' la riga scelta nell'elenco di serie.
    const wasUri = win.gFolder?.URI ?? folderTree.selectedRow?.uri;
    win.windowUtils.loadSheetUsingURIString(sheet, win.windowUtils.AUTHOR_SHEET);
    undo.push(() => win.windowUtils.removeSheetUsingURIString(sheet, win.windowUtils.AUTHOR_SHEET));

    mode = { name: MODE, active: false, canBeCompact: false };
    folderPane._modes[MODE] = mode;
    undo.push(() => {
      const uri = win.gFolder && !win.gFolder.server.hidden ? win.gFolder.URI : null;
      folderPane.activeModes = stockModes.split(",");
      delete folderPane._modes[MODE];
      if (uri) stockDisplayFolder(uri);
    });
    folderPane.activeModes = [MODE];
    // La preferenza salvata resta quella dell'utente: senza estensione torna la sua barra.
    XULStoreUtils.setValue("messenger", "folderTree", "mode", stockModes);

    folderTree.before(box, title);
    folderTree.after(foot);
    undo.push(() => { box.remove(); title.remove(); foot.remove(); });
    doc.getElementById("folderPaneContext").after(popup);
    undo.push(() => popup.remove());
    list.addEventListener("click", onClick);
    list.addEventListener("keydown", onKey);
    list.addEventListener("contextmenu", openMenu);
    list.addEventListener("dragstart", onDragStart);
    list.addEventListener("dragend", endDrag);
    for (const zone of [box, title]) {
      zone.addEventListener("dragover", onDragOver);
      zone.addEventListener("dragleave", clearMarks);
      zone.addEventListener("drop", onDrop);
    }

    doc.documentElement.insertBefore(bar, doc.body);
    undo.push(() => { bar.remove(); doc.body.classList.remove("dp-hidden"); });
    bar.addEventListener("click", event => guard(() => onBarClick(event)));
    bar.addEventListener("contextmenu", onBarMenu);
    bar.addEventListener("dragstart", onBarDragStart);
    bar.addEventListener("dragover", onBarDragOver);
    bar.addEventListener("dragleave", event => { if (!bar.contains(event.relatedTarget)) for (const n of [bar, ...bar.children]) n.classList.remove("dp-before", "dp-after", "dp-end"); });
    bar.addEventListener("drop", onBarDrop);
    bar.addEventListener("dragend", onBarDragEnd);
    const onSplit = () => guard(onSplitter);
    for (const type of ["splitter-collapsed", "splitter-expanded"]) {
      splitter.addEventListener(type, onSplit);
      undo.push(() => splitter.removeEventListener(type, onSplit));
    }

    if (hasFilters) {
      folderTree.parentElement.after(column);
      const stockChanged = quick.onFolderChanged;
      // Thunderbird riapplica i filtri alla cartella nuova solo con la puntina; il nostro resta sempre.
      quick.onFolderChanged = function () {
        stockChanged.call(this);
        if (focused() && !this.filterer.filterValues.sticky) this.updateSearch();
      };
      undo.push(() => {
        quick.onFolderChanged = stockChanged;
        column.remove();
        doc.body.classList.remove("dp-focus");
        quick.filterer.setFilterValue(FILTER, null);
        quick.updateSearch();
      });
      sliders.addEventListener("click", () => guard(toggleColumn));
      column.addEventListener("click", event => guard(() => onColumnClick(event)));
      column.addEventListener("contextmenu", onColumnMenu);
      column.addEventListener("dragstart", onColumnDragStart);
      column.addEventListener("dragover", onColumnDragOver);
      column.addEventListener("dragleave", clearColumn);
      column.addEventListener("drop", onColumnDrop);
      column.addEventListener("dragend", () => { draggedContact = null; clearColumn(); drawFocus(); });
    }

    const remember = () => { state.uri = folderTree.selectedRow?.uri ?? state.uri; model.save(); if (state.unreadOnly) model.refresh(); guard(drawBar); guard(drawFocus); };
    folderTree.addEventListener("select", remember);
    undo.push(() => folderTree.removeEventListener("select", remember));
    // Una cartella virtuale mostra solo cio' che e' gia' scaricato: su IMAP chiediamo
    // al server le novita' delle cartelle vere, come succede aprendole una per una.
    const update = () => {
      const row = folderTree.selectedRow;
      if (!row?.dpSources || row.dataset.serverType || Services.io.offline) return;
      for (const folder of row.dpSources) {
        if (folder.server.type != "imap") continue;
        try { folder.updateFolder(win.top.msgWindow); } catch (ex) { console.warn(ex); }
      }
    };
    folderTree.addEventListener("select", update);
    undo.push(() => folderTree.removeEventListener("select", update));

    // Notifiche, ricerca e "vai alla cartella" chiedono cartelle di altri account:
    // prima si passa all'account giusto, poi prosegue il codice di serie.
    win.displayFolder = target => {
      const folder = target instanceof Ci.nsIMsgFolder ? target : MailServices.folderLookup.getFolderForURL(target);
      if (folder && !folderPane.getRowForFolder(folder)) {
        const owner = model.ownerOf(folder);
        if (owner) {
          if (guard(() => show(owner, folder.URI))) return;
        }
      }
      stockDisplayFolder(target);
    };
    undo.push(() => { win.displayFolder = stockDisplayFolder; });

    model.panes.add(pane());
    // La prima scheda riparte da dove si era rimasti; le altre dalla cartella con cui sono nate.
    const wanted = win.tabOrWindow?.first ? state.uri ?? wasUri : wasUri ?? state.uri;
    const saved = wanted && MailServices.folderLookup.getFolderForURL(wanted);
    const valid = id => id && (model.group(id) || model.byKey(id));
    const has = (nodes, uri) => nodes.some(n => n.folder.URI == uri || has(n.children, uri));
    const keep = valid(state.sel) && (!saved || has(nodesFor(state.sel), wanted)) ? state.sel : null;
    const start = [keep, saved && model.ownerOf(saved), model.accounts()[0]?.key].find(valid);
    if (start) show(start, wanted);
  } catch (ex) {
    destroy();
    throw ex;
  }

  function pane() {
    const self = { refresh: () => guard(refresh), destroy };
    undo.push(() => model.panes.delete(self));
    return self;
  }
  return { refresh, destroy, show };
}

/* Avvio e spegnimento: aggancia il pannello a ogni scheda di posta, aperta o futura. */
/* global ExtensionCommon */
var { ExtensionSupport } = ChromeUtils.importESModule("resource:///modules/ExtensionSupport.sys.mjs");
var { AddonManager } = ChromeUtils.importESModule("resource://gre/modules/AddonManager.sys.mjs");

var duePannelli = class extends ExtensionCommon.ExtensionAPI {
  getAPI() {
    return { duePannelli: { start: async () => this.#start() } };
  }

  #model = null;
  #panes = new Map(); // finestra about:3pane -> pannello
  #tabmails = new Map(); // tabmail -> monitor
  #removing = false;

  #start() {
    if (this.#model) {
      return;
    }
    this.#model = createModel();
    const id = this.extension.id;
    this.addonListener = {
      onUninstalling: a => { if (a.id == id) this.#removing = true; },
      onOperationCancelled: a => { if (a.id == id) this.#removing = false; },
    };
    AddonManager.addAddonListener(this.addonListener);
    ExtensionSupport.registerWindowListener(id, {
      chromeURLs: ["chrome://messenger/content/messenger.xhtml"],
      onLoadWindow: win => this.#watch(win),
      onUnloadWindow: win => this.#tabmails.delete(win.document.getElementById("tabmail")),
    });
  }

  #watch(win) {
    const tabmail = win.document.getElementById("tabmail");
    const attach = tab => {
      if (tab.mode?.name == "mail3PaneTab") {
        this.#attach(win, tab);
      }
    };
    const monitor = {
      monitorName: "duePannelli",
      onTabOpened: attach,
      onTabClosing: tab => this.#panes.delete(tab.chromeBrowser?.contentWindow),
      onTabTitleChanged() {}, onTabSwitched() {}, onTabPersist() {}, onTabRestored() {},
    };
    tabmail.registerTabMonitor(monitor);
    this.#tabmails.set(tabmail, monitor);
    tabmail.tabInfo.forEach(attach);
  }

  /** Aspetta che il pannello di serie sia pronto, poi aggancia. Se qualcosa fallisce resta quello di serie. */
  async #attach(top, tab) {
    for (let i = 0; i < 300 && this.#model && !top.closed; i++) {
      const win = tab.chromeBrowser?.contentWindow;
      if (win?.location.href == "about:3pane" && win.openingState?.syntheticView) {
        return;
      }
      // openingState sparisce quando la scheda ha aperto la cartella con cui e' nata.
      if (win?.folderPane?.isInitialized && !win.openingState) {
        if (this.#panes.has(win)) {
          return;
        }
        try {
          this.#panes.set(win, createPane(win, this.#model));
        } catch (ex) {
          console.error("Barra a due pannelli: aggancio non riuscito, resta la barra di serie.", ex);
        }
        return;
      }
      await new Promise(r => top.setTimeout(r, 100));
    }
  }

  onShutdown(isAppShutdown) {
    if (isAppShutdown || !this.#model) {
      return;
    }
    ExtensionSupport.unregisterWindowListener(this.extension.id);
    AddonManager.removeAddonListener(this.addonListener);
    for (const [tabmail, monitor] of this.#tabmails) {
      tabmail.unregisterTabMonitor(monitor);
    }
    for (const [win, pane] of this.#panes) {
      if (!win.closed) {
        try { pane.destroy(); } catch (ex) { console.error(ex); }
      }
    }
    this.#model.destroy(this.#removing);
    this.#model = null;
    Services.obs.notifyObservers(null, "startupcache-invalidate");
  }
};
