# Barra a due pannelli per Thunderbird

*[English](README.md)*

Riporta in Thunderbird la barra laterale che a molti manca di Postbox: account sopra, e sotto solo le cartelle di quello scelto.

![Schermata, con account finti](docs/screenshot.it.png)

## Funzioni

- **Due pannelli**: account sopra, cartelle dell'account scelto sotto.
- **Gruppi di account**: Posta in arrivo, Bozze, Inviata, Cestino e così via unificate per ogni gruppo. Account e gruppi si riordinano col mouse.
- **Barra dei preferiti**: cartelle, account e gruppi a un clic, con un pulsante che nasconde la barra laterale.
- **Solo non letti**: il fulmine mostra solo account e cartelle con posta non letta.
- **Colonna dei filtri**: non letti, stella, allegati, etichette, contatti preferiti e date. Cmd/Ctrl+clic ne combina più di uno.
- **Ricerca**: i risultati si aprono subito come elenco di messaggi. L'estensione accende, una volta sola, l'opzione che Thunderbird ha già.

L'interfaccia è in italiano se Thunderbird è in italiano, altrimenti in inglese.

## Installazione

Serve **Thunderbird 162 o successivo**.

1. Scarica il file `.xpi` dall'[ultima versione](https://github.com/danielemarino/two-pane-sidebar/releases/latest).
2. In Thunderbird apri **Componenti aggiuntivi e temi**, clicca l'ingranaggio, poi **Installa componente aggiuntivo da file…**

Per aggiornare, installa la versione nuova sopra la vecchia. **Disinstallando si perdono i gruppi**; la posta non viene toccata.

## Da sapere

- È un'estensione di tipo [Experiment](https://webextension-api.thunderbird.net/en/latest/guides/experiments.html): ha accesso completo a Thunderbird e usa parti interne che ogni aggiornamento può cambiare. Se qualcosa si rompe, è fatta per togliersi di mezzo e lasciare la barra di serie.
- Provata su macOS con Thunderbird 162.0 e 163.0b4, con account di prova POP e IMAP. Windows e Linux non sono stati provati, e Gmail vero non è coperto dalle prove automatiche.
- Non si aggiorna da sola.

## Prove

Girano in profili Thunderbird separati con account finti, mai nel tuo. Servono macOS, Python 3 e Thunderbird **in italiano**, perché cercano le etichette italiane. Per `imap.py` serve anche Docker.

```sh
python3 test/prova.py /tmp/tb-test    # account POP, scenari principali
python3 test/guasto.py /tmp/tb-test   # guasti simulati, da lanciare dopo prova.py
python3 test/imap.py /tmp/tb-imap     # IMAP su un Dovecot locale
```

Con `TB_APP="/percorso/Thunderbird Beta.app"` si prova un'altra versione.

Per creare il pacchetto: `cd estensione && zip -r ../two-pane-sidebar.xpi . -x '.*'`

## Licenza

[MPL 2.0](LICENSE). Scritta con l'aiuto di Claude.

Progetto indipendente, non affiliato né approvato da Postbox, eM Client, Mozilla o MZLA. Postbox e Thunderbird sono marchi dei rispettivi proprietari.
