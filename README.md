# GridDispatch

Home-Assistant-Integration, die PV-Überschuss auf mehrere Geräte verteilt: nach
Priorität, innerhalb der Grenzen von Sicherungen und Hausanschluss, und so, dass
Geräte trotzdem rechtzeitig fertig werden.

> **⚠️ Hinweis / Warning**
>
> Diese Integration wurde mit KI entwickelt und kommt ohne Gewähr. Sie ersetzt
> keine Sicherung und keinen anderen Schutz der Elektroinstallation.
>
> This integration was developed with AI and comes without any warranty. It does
> not replace a fuse or any other protection of the electrical installation.

## Was sie macht

- **Überschuss verteilen.** Aus Netzleistung, laufenden Geräten und Batterien wird
  alle 10 Sekunden berechnet, was verfügbar ist. Wer oben steht, kommt zuerst dran.
- **Limits einhalten.** Sicherungen, Phasen oder Leitungen und der Netzbezug können
  begrenzt werden. Was nicht hineinpasst, startet nicht. Bei Überlast schaltet das
  unwichtigste Gerät ab, auch innerhalb seiner Mindestlaufzeit.
- **Rechtzeitig fertig werden.** Reicht der Überschuss nicht, wird die nötige Laufzeit
  bis zur Frist mit Netzstrom nachgeholt, auf Wunsch in den günstigsten Stunden.
- **Alles begründen.** Zu jedem Gerät steht, warum es läuft oder nicht.
- **Zuerst nur zuschauen.** Jedes neue Gerät beginnt im **Schattenmodus**: Man sieht,
  was passieren würde, geschaltet wird nichts.

## Installation

1. In HACS dieses Repository als benutzerdefiniertes Repository (Typ Integration)
   hinzufügen und herunterladen, oder `custom_components/griddispatch` in den
   Konfigurationsordner kopieren.
2. Home Assistant neu starten.
3. Unter *Einstellungen → Geräte & Dienste* **GridDispatch** hinzufügen und
   den Sensor am Netzanschluss auswählen.

## Einrichten

Auf der Seite der Integration werden angelegt, am besten in dieser Reihenfolge:

| Eintrag | Wofür |
|---|---|
| **Limit** | Sicherung oder Leitung: Strom, Phasen, optional ein Leistungs- oder Stromsensor. Ohne Sensor zählen nur die zugeordneten Geräte. |
| **Batterie** | Leistung und Ladestand. Bis zum eingestellten Ladestand hat die Batterie Vorrang, darüber die Geräte. |
| **Gerät** | Alles, was gesteuert werden soll, in vier Arten: |

| Art | Beispiel | Verhalten |
|---|---|---|
| Schaltbar | Boiler, Pumpe | ein oder aus |
| Regelbar | Wallbox, Heizstab | folgt dem Überschuss zwischen Minimum und Maximum, Stellgröße in W, kW oder A |
| Programm | Geschirrspüler, Waschmaschine | wird einmal gestartet und nie unterbrochen |
| Freigabesignal | beliebig | schaltet nur den Sensor *Freigegeben*, den Rest macht eine eigene Automation |

## Betriebsarten je Gerät

| Modus | Bedeutung |
|---|---|
| Schatten | nur anzeigen, was passieren würde (Standard) |
| Automatik | wird gesteuert |
| Ein | läuft auch ohne Überschuss, Limits gelten weiter |
| Aus | bleibt aus. Ein laufendes Programm wird noch fertig |

Mit *Automatische Steuerung* lässt sich alles auf einmal abschalten. Danach verhält sich
jedes Gerät wie im Schattenmodus; laufende Geräte bleiben an.

Wird ein Gerät von Hand geschaltet, lässt die Integration es eine Zeit lang in Ruhe
(Standard 120 Minuten). Wer den Modus wählt, beendet diese Pause.

## Gut zu wissen

- **Leistungssensoren lohnen sich.** Ohne Sensor rechnet die Integration mit der
  eingetragenen Leistung. Schaltet ein Thermostat das Gerät selbst ab, ist das falsch.
- **Regelbare Geräte ohne Einschalter** werden zum Stoppen auf den kleinsten Wert
  gesetzt. Das genügt nur, wenn das Gerät dann wirklich stoppt.
- **Fehlt der Netzsensor**, startet nichts mehr mit Überschuss; nach fünf Minuten
  schalten die Geräte ab, die mit Überschuss laufen. Fehlt der Sensor eines Limits,
  startet dahinter nichts Neues.
- **Kommende Preise** werden aus den Attributen des Preissensors gelesen, wenn sie als
  Liste mit Beginn und Preis vorliegen. Wird das Format nicht erkannt, startet das
  Gerät zum spätesten möglichen Zeitpunkt.
- **Beim Beenden oder Neustarten** wird nichts geschaltet.

## Grenzen

- Batterien werden berücksichtigt, aber nicht gesteuert.
- Es gibt keine PV-Vorhersage; geplant wird nur nach Frist und Preis.
- Die Reaktion dauert einige Sekunden bis Minuten. Ein Limit verhindert dauerhafte
  Überlast, keine kurzen Spitzen.

## Entwicklung

```sh
pip install -r requirements_test.txt ruff
ruff check . && ruff format --check . && pytest
node --test tests/js/*.test.mjs
```

## Lizenz

MIT
