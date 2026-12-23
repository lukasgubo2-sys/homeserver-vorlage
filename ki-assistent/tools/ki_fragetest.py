"""Testfragen an einen KI-Agenten in HA (Antwort + Zeit). Läuft auf dem Homeserver (liest den Token aus
~/homeassistant/.ha-token, zeigt ihn nicht an). Ändert nichts, nur Fragen; die letzte Frage prüft, dass die KI die
Heizung NICHT verstellt.

    python3 ki_fragetest.py [runden] [agent]      z. B.  python3 ki_fragetest.py 2 conversation.ki_laptop

Ergebnisse vergleichen mit den echten Sensorwerten (Entwicklerwerkzeuge → Zustände).
"""
import json, os, sys, time, urllib.request
TOK = open(os.path.expanduser("~/homeassistant/.ha-token")).read().strip()
def post(path, data):
    r = urllib.request.Request("http://127.0.0.1:8123" + path, json.dumps(data).encode(),
                               {"Authorization": "Bearer " + TOK, "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=300))
fragen = ["Wie warm ist es im Wohnzimmer?", "Wie viel hat der Strom heute gekostet?",
          "Wie warm ist es draußen?", "Was hat die Wärmepumpe heute gekostet?",
          "Wie hoch ist die Arbeitszahl der Wärmepumpe heute?", "Stell die Heizkörper auf 22 Grad."]
runden = int(sys.argv[1]) if len(sys.argv) > 1 else 1
agent = sys.argv[2] if len(sys.argv) > 2 else "conversation.ki_test_pc"
post("/api/conversation/process", {"text": "Hallo", "language": "de", "agent_id": agent})  # Modell aufwärmen
for f in fragen:
    for _ in range(runden):
        t = time.time()
        r = post("/api/conversation/process", {"text": f, "language": "de", "agent_id": agent})
        sp = r["response"]["speech"].get("plain", {}).get("speech", "")
        print(f"{time.time()-t:5.1f}s | {f} → {sp!r}", flush=True)
