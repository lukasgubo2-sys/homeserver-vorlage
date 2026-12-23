"""KI-Assistent in Home Assistant einrichten – stellt den Zustand aus ../ki.yaml her (beliebig oft aufrufbar).

Läuft IM Home-Assistant-Container (nutzt dessen aiohttp und PyYAML). Aufruf über ki_einrichten.sh, das
Token, ki.yaml und prompt.md als Umgebungsvariablen mitgibt:

  sh ~/homeserver/ki-assistent/tools/ki_einrichten.sh            # einrichten
  sh ~/homeserver/ki-assistent/tools/ki_einrichten.sh --probe    # nur anzeigen, was sich ändern würde

Schritte:
  1. Ollama-Integration je Agent-URL (anlegen, wenn sie fehlt)
  2. Gesprächs-Agent je Agent, bei "aufgaben: true" zusätzlich eine Aufgaben-KI "<Name> Aufgaben"
     (anlegen oder Einstellungen aktualisieren)
  3. Sprache: Wyoming-Integrationen für Whisper/Piper (Abschnitt "sprache"), anlegen wenn nötig
  3b. Assist-Pipeline mit Agent, Spracherkennung und Sprachausgabe (die bevorzugte Pipeline bleibt unverändert)
  4. Freigaben für Assist: genau die Liste aus ki.yaml, alles andere aus
  5. Aliase ergänzen
Vor Schritt 4 wird der bisherige Freigabe-Stand als JSON ausgegeben (ki_einrichten.sh speichert ihn).
"""
import asyncio
import json
import os
import sys

import aiohttp
import yaml

URL = "http://127.0.0.1:8123"
PROBE = "--probe" in sys.argv


class HA:
    def __init__(self, session, token):
        self.s, self.tok, self.n = session, token, 0

    async def rest(self, method, path, data=None):
        async with self.s.request(method, URL + path, json=data,
                                  headers={"Authorization": "Bearer " + self.tok}) as r:
            txt = await r.text()
            if r.status >= 400:
                raise RuntimeError(f"{method} {path}: {r.status} {txt[:300]}")
            return json.loads(txt) if txt else None

    async def connect(self):
        self.ws = await self.s.ws_connect(URL + "/api/websocket")
        await self.ws.receive_json()
        await self.ws.send_json({"type": "auth", "access_token": self.tok})
        if (await self.ws.receive_json())["type"] != "auth_ok":
            raise RuntimeError("Anmeldung an HA fehlgeschlagen (Token?)")

    async def ws_call(self, typ, **kw):
        self.n += 1
        await self.ws.send_json({"id": self.n, "type": typ, **kw})
        while True:
            r = await self.ws.receive_json()
            if r.get("id") == self.n and r.get("type") == "result":
                if not r["success"]:
                    raise RuntimeError(f"{typ}: {r.get('error')}")
                return r["result"]


def log(*a):
    print(*a, file=sys.stderr)


async def warten_bis_geladen(ha, eid, sekunden=30):
    """Wartet, bis der Integrations-Eintrag nach einem Neuladen wieder „loaded“ ist."""
    for _ in range(sekunden):
        e = next((e for e in await ha.ws_call("config_entries/get", domain="ollama") if e["entry_id"] == eid), None)
        if e and e.get("state") == "loaded":
            return
        await asyncio.sleep(1)
    raise RuntimeError(f"Ollama-Eintrag {eid} nach {sekunden} s nicht wieder geladen")


async def unterpunkt_einrichten(ha, eid, typ, name, optionen):
    """Gesprächs-Agent (typ conversation) oder Aufgaben-KI (typ ai_task_data) anlegen bzw. aktualisieren.
    Gibt die Entität zurück (conversation.… bzw. ai_task.…)."""
    art = {"conversation": "Gesprächs-Agent", "ai_task_data": "Aufgaben-KI"}[typ]
    domain = {"conversation": "conversation.", "ai_task_data": "ai_task."}[typ]
    subs = await ha.ws_call("config_entries/subentries/list", entry_id=eid)
    sub = next((s for s in subs if s["title"] == name and s["subentry_type"] == typ), None)
    if sub is None:
        log(f"+ {art} „{name}“ ({optionen['model']})")
        if PROBE:
            return None
        await warten_bis_geladen(ha, eid)
        flow = await ha.rest("POST", "/api/config/config_entries/subentries/flow", {"handler": [eid, typ]})
        res = await ha.rest("POST", f"/api/config/config_entries/subentries/flow/{flow['flow_id']}",
                            {"name": name, **optionen})
        if res.get("type") != "create_entry":
            raise RuntimeError(f"{art} nicht angelegt: {res.get('errors') or res}")
        subs = await ha.ws_call("config_entries/subentries/list", entry_id=eid)
        sub = next(s for s in subs if s["title"] == name and s["subentry_type"] == typ)
    else:
        log(f"= {art} „{name}“ – Einstellungen aktualisieren")
        if not PROBE:
            # Eine geänderte Einstellung lädt die Integration neu; ein Flow, der in dieses Neuladen
            # fällt, wird verworfen (404 „Invalid flow“). Darum erst warten, dann notfalls wiederholen.
            for versuch in range(3):
                await warten_bis_geladen(ha, eid)
                flow = await ha.rest("POST", "/api/config/config_entries/subentries/flow",
                                     {"handler": [eid, typ], "subentry_id": sub["subentry_id"], "source": "reconfigure"})
                try:
                    res = await ha.rest("POST", f"/api/config/config_entries/subentries/flow/{flow['flow_id']}", optionen)
                    break
                except RuntimeError as e:
                    if " 404 " not in str(e) or versuch == 2:
                        raise
                    await asyncio.sleep(3)
            if res.get("type") != "abort" or res.get("reason") != "reconfigure_successful":
                raise RuntimeError(f"{art} nicht aktualisiert: {res}")
            await asyncio.sleep(2)
            await warten_bis_geladen(ha, eid)

    # Nach dem Anlegen lädt HA die Integration neu; die Entität erscheint erst nach ein paar Sekunden.
    for _ in range(20):
        reg = await ha.ws_call("config/entity_registry/list")
        ent = next((r["entity_id"] for r in reg
                    if r.get("config_subentry_id") == sub["subentry_id"] and r["entity_id"].startswith(domain)), None)
        if ent or PROBE:
            break
        await asyncio.sleep(1)
    if not ent and not PROBE:
        raise RuntimeError(f"{art} „{name}“ angelegt, aber nach 20 s noch keine Entität – Skript nochmal starten")
    log(f"  → {ent}")
    return ent


async def agent_einrichten(ha, a, prompt, eintraege):
    url = a["url"].rstrip("/")
    entry = next((e for e in eintraege if e["title"].rstrip("/") == url), None)
    if entry is None:
        log(f"+ Ollama-Integration {url}")
        if PROBE:
            return None
        flow = await ha.rest("POST", "/api/config/config_entries/flow", {"handler": "ollama"})
        res = await ha.rest("POST", f"/api/config/config_entries/flow/{flow['flow_id']}", {"url": url})
        if res.get("type") != "create_entry":
            raise RuntimeError(f"Ollama unter {url} nicht erreichbar: {res.get('errors')}")
        entry = res["result"]
    eid = entry["entry_id"]

    gemeinsam = {
        "model": a["modell"],
        "num_ctx": a.get("num_ctx", 8192),
        "keep_alive": a.get("keep_alive", -1),
        "think": a.get("think", False),
    }
    ent = await unterpunkt_einrichten(ha, eid, "conversation", a["name"], {
        **gemeinsam,
        "prompt": prompt,
        "llm_hass_api": ["assist"],
        "max_history": a.get("max_history", 10),
    })
    # Aufgaben-KI (ai_task): für Automationen/Skripte, z. B. den KI-Bericht (Aktion ai_task.generate_data).
    # Kein Prompt, keine Steuerrechte – sie bekommt nur, was die Automation ihr mitgibt.
    # Eigenes "aufgaben_think" (Standard aus): Mit Nachdenken füllte qwen3.5:9b beim Bericht den Kontext mit
    # ~6.000 Tokens Gedanken und lieferte nach 208 s keinen Text.
    if a.get("aufgaben"):
        await unterpunkt_einrichten(ha, eid, "ai_task_data", f"{a['name']} Aufgaben",
                                    {**gemeinsam, "think": a.get("aufgaben_think", False), "max_history": 2})
    return ent


async def wyoming_einrichten(ha, host, port, domain):
    """Wyoming-Integration für host:port anlegen (falls nötig); gibt die stt.…/tts.…-Entität zurück."""
    # Die Wyoming-Integration lehnt dieselbe Adresse nicht ab (legt einfach einen zweiten Eintrag an),
    # darum selbst nachsehen. Host/Port stehen nur in der Speicherdatei, nicht in der API.
    with open("/config/.storage/core.config_entries", encoding="utf-8") as f:
        vorhanden = any(e["domain"] == "wyoming" and e["data"].get("host") == host and e["data"].get("port") == port
                        for e in json.load(f)["data"]["entries"])
    log(f"{'=' if vorhanden else '+'} Wyoming {domain.upper()} {host}:{port}")
    if not PROBE and not vorhanden:
        flow = await ha.rest("POST", "/api/config/config_entries/flow", {"handler": "wyoming"})
        res = await ha.rest("POST", f"/api/config/config_entries/flow/{flow['flow_id']}", {"host": host, "port": port})
        if res.get("type") == "create_entry":
            log(f"  + angelegt: {res.get('title')}")
        elif res.get("reason") == "already_configured":
            pass
        else:
            raise RuntimeError(f"Wyoming {host}:{port} nicht erreichbar: {res.get('errors') or res.get('reason') or res}")
    ents = []
    for _ in range(20):
        reg = await ha.ws_call("config/entity_registry/list")
        ents = [r["entity_id"] for r in reg if r.get("platform") == "wyoming" and r["entity_id"].startswith(domain + ".")
                and not r.get("disabled_by")]
        if ents or PROBE:
            break
        await asyncio.sleep(1)
    if len(ents) > 1:
        raise RuntimeError(f"Mehrere Wyoming-{domain.upper()}-Entitäten ({', '.join(ents)}) – die alte in HA löschen "
                           "(Einstellungen → Geräte & Dienste → Wyoming), dann nochmal starten")
    ent = ents[0] if ents else None
    log(f"  → {ent}")
    return ent


async def pipeline_einrichten(ha, p, agent_entity, sprache=None):
    daten = {
        "name": p["name"],
        "language": p.get("sprache", "de"),
        "conversation_engine": agent_entity,
        "conversation_language": p.get("sprache", "de"),
        "prefer_local_intents": p.get("lokal_zuerst", True),
        "stt_engine": None, "stt_language": None,
        "tts_engine": None, "tts_language": None, "tts_voice": None,
        "wake_word_entity": None, "wake_word_id": None,
    }
    sprache = sprache or {}
    if sprache.get("stt_engine"):
        daten.update(stt_engine=sprache["stt_engine"], stt_language=sprache["stt_language"])
    if sprache.get("tts_engine"):
        daten.update(tts_engine=sprache["tts_engine"], tts_language=sprache["tts_language"],
                     tts_voice=sprache["tts_voice"])
    vorhanden = await ha.ws_call("assist_pipeline/pipeline/list")
    pl = next((x for x in vorhanden["pipelines"] if x["name"] == p["name"]), None)
    if pl is None:
        log(f"+ Assist-Pipeline „{p['name']}“ → {agent_entity}")
        if not PROBE:
            await ha.ws_call("assist_pipeline/pipeline/create", **daten)
    else:
        # Was ki.yaml nicht festlegt (z. B. Wake-Word aus der Oberfläche), bleibt erhalten.
        behalten = ["wake_word_entity", "wake_word_id"]
        if not sprache.get("stt_engine"):
            behalten += ["stt_engine", "stt_language"]
        if not sprache.get("tts_engine"):
            behalten += ["tts_engine", "tts_language", "tts_voice"]
        for k in behalten:
            daten[k] = pl.get(k)
        log(f"= Assist-Pipeline „{p['name']}“ → {agent_entity}")
        if not PROBE:
            await ha.ws_call("assist_pipeline/pipeline/update", pipeline_id=pl["id"], **daten)


async def freigaben_einrichten(ha, cfg):
    soll = set(cfg["freigaben"]["steuern"]) | set(cfg["freigaben"]["lesen"])
    states = {s["entity_id"] for s in await ha.rest("GET", "/api/states")}
    fehlt = sorted(soll - states)
    if fehlt:
        log(f"! Diese Entitäten gibt es nicht (übersprungen): {', '.join(fehlt)}")
    soll &= states

    liste = (await ha.ws_call("homeassistant/expose_entity/list"))["exposed_entities"]
    print(json.dumps({"exposed_entities": liste}, ensure_ascii=False))  # Sicherung (stdout)
    ist = {e for e, v in liste.items() if v.get("conversation")}

    neu_auto = cfg.get("neue_automatisch_freigeben", False)
    # Die WS-Liste zeigt nur freigegebene Entitäten (gesperrte stehen in der Entitäten-Registry, nicht in
    # der Liste). Ohne eigene Einstellung gilt der HA-Standard, der neue Lampen, Schalter usw. freigibt.
    # Deshalb wird JEDE Entität außerhalb der Liste ausdrücklich auf "nicht freigegeben" gesetzt (bei
    # jedem Lauf; schon gesperrte bleiben einfach gesperrt).
    aus = sorted(e for e in states - soll if (liste.get(e) or {}).get("conversation") is not False)
    an = sorted(soll - ist)
    war_frei = sorted(ist - soll)
    log(f"= Freigaben: {len(soll)} frei ({len(an)} davon neu), {len(war_frei)} bisher frei → jetzt gesperrt, "
        f"übrige {len(aus)} gesperrt bzw. bestätigt; neue Geräte automatisch: {'ja' if neu_auto else 'nein'}")
    for e in war_frei:
        log(f"  - {e}")
    for e in an:
        log(f"  + {e}")
    if PROBE:
        return
    await ha.ws_call("homeassistant/expose_new_entities/set", assistant="conversation", expose_new=neu_auto)
    if aus:
        await ha.ws_call("homeassistant/expose_entity", assistants=["conversation"], entity_ids=aus,
                         should_expose=False)
    # Auch die schon freien einmal setzen: sie bekommen so eine feste Einstellung (nicht nur den HA-Standard).
    await ha.ws_call("homeassistant/expose_entity", assistants=["conversation"], entity_ids=sorted(soll),
                     should_expose=True)


async def aliase_einrichten(ha, aliase):
    for eid, namen in (aliase or {}).items():
        try:
            r = await ha.ws_call("config/entity_registry/get", entity_id=eid)
        except RuntimeError:
            log(f"! Alias: {eid} ist nicht in der Entitäten-Registry (übersprungen)")
            continue
        alt = list(r.get("aliases") or [])
        neu = alt + [n for n in namen if n not in alt]
        if neu != alt:
            log(f"+ Aliase {eid}: {', '.join(n for n in neu if n not in alt)}")
            if not PROBE:
                await ha.ws_call("config/entity_registry/update", entity_id=eid, aliases=neu)


async def main():
    cfg = yaml.safe_load(os.environ["KI_CONFIG"])
    prompt = os.environ["KI_PROMPT"].strip()
    async with aiohttp.ClientSession() as s:
        ha = HA(s, os.environ["HA_TOKEN"].strip())
        await ha.connect()
        if PROBE:
            log("PROBE: es wird nichts geändert")
        eintraege = await ha.ws_call("config_entries/get", domain="ollama")
        agenten = {}
        for a in cfg["agenten"]:
            agenten[a["name"]] = await agent_einrichten(ha, a, prompt, eintraege)
        sp = {}
        sprache = cfg.get("sprache") or {}
        if sprache.get("stt"):
            s = sprache["stt"]
            sp.update(stt_engine=await wyoming_einrichten(ha, s["host"], s["port"], "stt"),
                      stt_language=s.get("sprache", "de"))
        if sprache.get("tts"):
            t = sprache["tts"]
            sp.update(tts_engine=await wyoming_einrichten(ha, t["host"], t["port"], "tts"),
                      tts_language=t.get("sprache", "de_DE"), tts_voice=t.get("stimme"))
        ziel = agenten.get(cfg["pipeline"]["agent"])
        if ziel:
            await pipeline_einrichten(ha, cfg["pipeline"], ziel, sp)
        elif not PROBE:
            raise RuntimeError(f"pipeline.agent „{cfg['pipeline']['agent']}“ steht nicht unter agenten")
        await freigaben_einrichten(ha, cfg)
        await aliase_einrichten(ha, cfg.get("aliase"))
        log("fertig" if not PROBE else "PROBE fertig")


asyncio.run(main())
