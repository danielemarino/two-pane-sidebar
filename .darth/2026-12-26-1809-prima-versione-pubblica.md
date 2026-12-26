# Prima versione pubblica, 0.9.0

**Perché**: riportare in Thunderbird la barra laterale di Postbox, che non è più sviluppato, e renderla disponibile a tutti. Il lavoro fino alla 0.8.0 è nato in un archivio privato; qui si riparte da un solo commit pulito.

**Cosa cambia**
- `estensione/`: barra a due pannelli, gruppi, preferiti, ricerca e colonna dei filtri. Rispetto alla 0.8.0 i testi sono anche in inglese: italiano se Thunderbird è in italiano, inglese in tutti gli altri casi.
- `test/`: prove su account finti POP e IMAP e sui guasti simulati. In `test/pacchetti/` ci sono le versioni precedenti, che servono alle prove di aggiornamento.
- README in inglese e italiano, licenza MPL 2.0.

**Decisioni e alternative scartate**
- Testi tradotti con la funzione `L(it, en)` accanto al loro uso: due lingue e un file solo non giustificano un sistema più grande.
- L'identificativo dell'estensione resta quello delle versioni private: cambiandolo, chi la usa già perderebbe i gruppi.

**Da sapere**
- Usa parti interne di Thunderbird: un aggiornamento può romperla.
- Provata su macOS con Thunderbird 162.0 e 163.0b4. Non provati Windows, Linux e Gmail vero.
