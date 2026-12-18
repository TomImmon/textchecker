# TextChecker

Desktop-App (Windows) zum Prüfen und Bearbeiten von Word-Dokumenten (`.docx`) mit
modular nachrüstbaren Aufgaben. Jede Aufgabe kann auf das **ganze Dokument**, ein
**Kapitel** oder einen **mit der Maus markierten Abschnitt** angewendet werden. Zu jedem
Lauf wird ein **Protokoll** (JSON + HTML) geschrieben.

Word muss nicht installiert sein. Das Original wird nie überschrieben, ohne vorher
eine Sicherungskopie anzulegen.

## Start

```
start.bat                 (richtet beim ersten Start die Python-Umgebung ein)
start.bat datei.docx      (öffnet direkt ein Dokument)
```

Alternativ kann man in der eingerichteten Umgebung `python -m textchecker` aufrufen.
Eine EXE ohne Python-Installation baut `build_exe.bat` (Ergebnis: `dist\TextChecker\`).

## Bedienung

1. **Öffnen**: über das Menü oder per Drag & Drop einer `.docx` auf das Fenster.
2. **Bereich wählen**:
   * *Ganzes Dokument*
   * *Kapitel*: links im Kapitelbaum anklicken. Das Kapitel umfasst seine Unterkapitel.
     Kapitel werden aus den Überschriften-Formatvorlagen bzw. der Gliederungsebene erkannt.
   * *Markierter Abschnitt*: im Text mit der Maus markieren.
3. **Aufgabe wählen**, Optionen setzen, dann **Analysieren**.
4. **Funde prüfen**: Ein Klick zeigt die Stelle im Text. Über das Häkchen wird ein Fund
   angenommen oder abgelehnt.
5. **Anwenden**: Nur die angehakten Funde werden umgesetzt. Danach mit *Speichern unter* sichern.
   Vorschlag für den Dateinamen ist `<Name>_checked.docx`.

In der Ansicht erscheinen unsichtbare Zeichen als rotes **¤**, Sonder-Leerzeichen als
blaues **·** und unsichtbar formatierter Text grau durchgestrichen.

## Aufgaben

### a) KI-Check simpel (unsichtbare Zeichen)

* Prüft auf unsichtbare Unicode-Zeichen, zum Beispiel Zero-Width-Zeichen,
  Richtungssteuerzeichen, Unicode-Tag-Zeichen (diese werden dekodiert und als Text angezeigt)
  und Sonder-Leerzeichen.
* Optional prüft sie auch **unsichtbar formatierten Text** (ausgeblendet, weiße Schrift
  ohne Hintergrund, Schrift ≤ 2 pt) und **Dokumenteigenschaften** wie „Autor: ChatGPT“.
  Letzteres nur, wenn das ganze Dokument geprüft wird.
* Entfernen erst nach Bestätigung, **direkt** oder als **Word-Änderungsverfolgung**.
  Bei Änderungsverfolgung kann man in Word jede Löschung annehmen oder ablehnen.
  Die Formatierung bleibt erhalten.
* Konfiguration: *Konfiguration → Einstellungen → Unsichtbare Zeichen*. Dort steht je
  Zeichengruppe die Aktion: *entfernen*, *ersetzen* oder *nur melden* (= nicht vorausgewählt).

### b) KI-Check erweitert (Sprachmuster → Kommentare)

* Diese Aufgabe korrigiert **nichts**. Jeder Fund wird als **Word-Kommentar** genau an
  der Textstelle eingefügt, mit Kategorie, Erklärung, Gewicht und Regel-ID.
* Geprüft werden Chatbot-Reste, Markdown-Reste, typische Floskeln, Satzbau-Muster,
  gleichförmige Satzlängen, Typografie (—, “ ”, Emojis) und fette „Begriff:“-Listen.
* Das Regelwerk (deutsch) steht in `config/rules_de.yaml` und lässt sich auch im
  Konfigurationsdialog bearbeiten. Regeln mit Gewicht 1 sind schwache Indizien; wie viele
  davon gezeigt werden, regelt das „Mindest-Gewicht“.
* Bereits vorhandene KI-Check-Kommentare werden erkannt und nicht erneut vorausgewählt.
* Im Protokoll steht zusätzlich eine grobe Einschätzung je Kapitel
  (gewichtete Indizien pro 1000 Wörter).

> Die Funde sind **Indizien, keine Beweise**. Viele Muster kommen auch in menschlichen
> Texten vor. Die Bewertung bleibt beim Menschen.

### c) Wörtliche Rede (Zeichensetzung)

Diese Aufgabe prüft, ob Leerzeichen und Satzzeichen im Zusammenspiel mit den
Anführungszeichen stimmen. Grundlage sind die Duden-Regeln:

```
Er sagte: „Ich komme.“          „Ich komme“, sagte er.          „Kommst du?“, fragte er.
„Ich komme“, sagte er, „aber später.“                          Er fragte: „Kommst du?“
```

Geprüft werden 19 Regeln (WR-01 … WR-19):

* Leerzeichen innen und außen an den Anführungszeichen
* Komma vor oder hinter dem schließenden Zeichen
* Schlusspunkt vor einem nachgestellten Begleitsatz
* fehlendes Komma vor dem Begleitsatz, auch nach ? und !
* ? oder ! außerhalb der Rede
* doppelter Satzschluss („…?“.) und Punkt außerhalb der Rede nach Doppelpunkt
* Leerzeichen vor Satzzeichen
* fehlendes Komma vor fortgesetzter Rede
* fehlender Doppelpunkt nach der Redeeinleitung
* Kleinschreibung am Redeanfang
* Anführungszeichen ohne Gegenstück (eine Rede über mehrere Absätze wird erkannt)
* uneinheitliche oder nicht-deutsche Anführungszeichen
* verschachtelte Rede ohne halbe Anführungszeichen

Es gibt zwei Modi:

* **Prüfen** (Standard): Jeder Fund wird ein Word-Kommentar mit Erklärung und
  Korrekturvorschlag. Der Text bleibt unverändert.
* **Korrigieren**: Funde mit eindeutigem Vorschlag werden nach Bestätigung korrigiert,
  standardmäßig als Änderungsverfolgung. Unsichere Hinweise (Gewicht 1) sind nicht
  vorausgewählt. Funde ohne Vorschlag werden kommentiert.

Die Konfiguration steht in `config/direct_speech.yaml`. Dort lässt sich jede Regel ein-
und ausschalten und gewichten, außerdem steht dort die Liste der Verben, die eine Rede
einleiten oder begleiten (sagte, fragte, rief …).

### d) Anführungszeichen umwandeln

Diese Aufgabe wandelt alle Anführungszeichen einheitlich um, wahlweise in
**deutsche „…“ ‚…‘ (99-66)** oder in **Guillemets »…« ›…‹**:

* Gerade, englische, schweizerische und gemischte Zeichen werden erkannt. Ob ein Zeichen
  öffnet oder schließt, ergibt sich aus dem Kontext.
* Verschachtelte doppelte Anführungen werden optional zu halben.
* Apostrophe (geht's) und Zoll-Zeichen (27") bleiben unangetastet. Optional werden gerade
  Apostrophe in ’ umgewandelt.
* Ist die Richtung eines Zeichens unklar oder fehlt ein Gegenstück, wird das Zeichen
  gemeldet, aber nicht vorausgewählt.
* Die Umwandlung erfolgt direkt oder als Änderungsverfolgung.

## Protokolle

Sie liegen im Ordner `logs/` neben dem Dokument, je Lauf als
`JJJJ-MM-TT_HHMMSS_<aufgabe>_<dokument>.json` und `.html`. Jedes Protokoll enthält:

* Zeitpunkt, Benutzer, Dokument und SHA-256 der geladenen Datei
* gewählten Bereich, Optionen und eine Kopie der verwendeten Konfiguration
* je Fund: Ort (Kapitel, Absatz, Position), Kontext mit sichtbar gemachten Zeichen
  (`⟦U+200B⟧`), Regel und Entscheidung
  (*angewendet* / *abgelehnt* / *übersprungen* / *fehler*)
* nach dem Speichern zusätzlich Zieldatei und deren SHA-256

## Neue Aufgabe nachrüsten

`plugins/VORLAGE_aufgabe.py.txt` nach `plugins/<name>.py` kopieren und anpassen, dann
TextChecker neu starten. Die Aufgabe erscheint automatisch in der Auswahlliste. Eingebaute
Aufgaben liegen in `textchecker/tasks/`.

Eine Aufgabe implementiert diese Methoden:

| Methode | Zweck |
|---|---|
| `options(ctx)` | Einstellungen, die vor dem Lauf in der Oberfläche erscheinen |
| `analyze(ctx, scope, opts)` | liefert `Finding`s und ändert das Dokument nicht |
| `apply(ctx, findings, opts)` | setzt die bestätigten Funde um und liefert `Change`s |
| `summary(...)` | optional, zusätzliche Kennzahlen fürs Protokoll |
| `validate_config(name, data)` | optional, prüft die eigene YAML-Konfiguration vor dem Speichern |

Hilfsfunktionen in `textchecker.core.textops`:

* `remove_range` (Löschen, Ersetzen oder bei `start == end` Einfügen, jeweils direkt oder
  als Änderungsverfolgung)
* `add_comment` (exakt verankert)
* `isolate_runs`

Für Aufgaben mit Korrekturvorschlägen gibt es zusätzlich `textchecker.core.fixes`:

* `Fix`
* `apply_fixes` (mit Konfliktauflösung)
* `add_comments`
* `mark_already_commented`

Der Parser für Anführungszeichen liegt in `textchecker.core.quotes`.

## Aufbau

```
textchecker/
  core/          document_model (Absätze ↔ XML-Positionen, Kapitel), scope, textops,
                 task_base (Plugin-Schnittstelle), registry, changelog, config, formatting
  gui/           main_window, document_view, config_dialog
  tasks/         ki_check_simple, ki_check_advanced, direct_speech, quote_convert
  default_config/  Standardwerte (werden beim ersten Start nach config/ kopiert)
config/          Ihre Konfiguration (wird automatisch angelegt)
plugins/         nachgerüstete Aufgaben
tests/           pytest-Tests inkl. präpariertem Beispieldokument (make_sample.py)
```

**Bewusste Grenzen:**

* Geprüft wird nur der Haupttext inklusive Tabellen, nicht Kopf- und Fußzeilen,
  Fußnoten oder Textfelder.
* Das Regelwerk ist nur auf Deutsch.
* Es gibt keine LLM-Anbindung.

## Tests

```
.venv\Scripts\python -m pytest
.venv\Scripts\python tests\make_sample.py beispiel.docx   (Testdokument erzeugen)
```
