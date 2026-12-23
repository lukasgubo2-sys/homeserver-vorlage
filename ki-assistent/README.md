# KI-Assistent

Ein Sprach-Assistent in Home Assistant, der ohne Cloud läuft. Das Modell rechnet auf einem zweiten Rechner, der nicht immer an sein muss.

| Teil | Aufgabe |
|---|---|
| [ki.yaml](ki.yaml) | Agenten, Sprache, Pipeline und welche Entitäten die KI sehen oder schalten darf |
| [prompt.md](prompt.md) | Anweisung an die KI, mit Beispiel-Beschreibung des Hauses |
| [tools/ki_einrichten.sh](tools/ki_einrichten.sh) | stellt in Home Assistant genau den Zustand aus `ki.yaml` her |
| [tools/ki_fragetest.py](tools/ki_fragetest.py) | stellt Testfragen und zeigt Antwort und Dauer |
| [tools/energie_bericht.py](tools/energie_bericht.py) | rechnet Kennzahlen aus InfluxDB, Grundlage für den Tages- und Wochenbericht |
| [tools/bericht_anweisung.md](tools/bericht_anweisung.md) | Satzvorlagen für den Tagesbericht |

Dazu gehören in Home Assistant [ki_bericht.yaml](../homeassistant/config/ki_bericht.yaml), [ki_sprache.yaml](../homeassistant/config/ki_sprache.yaml),
[schnellantworten.yaml](../homeassistant/config/schnellantworten.yaml), [strompreis.yaml](../homeassistant/config/strompreis.yaml) und
[sparen.yaml](../homeassistant/config/sparen.yaml).

## Einrichten

1. Auf dem KI-Rechner Ollama installieren, ein Modell laden und den Dienst im Netz erreichbar machen (`OLLAMA_HOST=0.0.0.0`). Den Port 11434 nur für
   Heimnetz oder Tailscale öffnen, Ollama hat keine Anmeldung.
2. Für Sprache Whisper (Port 10300) und Piper (Port 10200) als Wyoming-Dienste starten.
3. In `ki.yaml` Adresse und Modell eintragen, die Freigaben an die eigenen Entitäten anpassen. Alles, was dort nicht steht, sieht die KI nicht.
4. `prompt.md` auf das eigene Haus umschreiben.
5. Erst ansehen, dann einrichten:
   ```sh
   sh ~/homeserver/ki-assistent/tools/ki_einrichten.sh --probe
   sh ~/homeserver/ki-assistent/tools/ki_einrichten.sh
   ```

## Erfahrungen

- Kleine Modelle rechnen und vergleichen unzuverlässig. Deshalb rechnet `energie_bericht.py` alles fertig aus, und die KI füllt nur Satzvorlagen.
- Hinweise und Wochenbericht sind feste Sätze ohne KI. So steht nie eine erfundene Zahl darin.
- Häufige Fragen beantwortet Home Assistant selbst (Schnellantworten). Das geht sofort und auch, wenn der KI-Rechner aus ist.
- Nachdenken (`think`) macht das getestete 9B-Modell langsamer, aber ohne erfand es Messwerte.
- Heizung nur zum Lesen freigeben. Schalten sollte die KI nur, was keinen Schaden anrichtet.
