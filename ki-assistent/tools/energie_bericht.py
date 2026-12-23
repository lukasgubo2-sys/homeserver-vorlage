#!/usr/bin/env python3
"""Energie-Bericht: Kennzahlen aus InfluxDB für den KI-Assistenten (Schritt 1, siehe ../README.md).

Lokale Sprachmodelle rechnen schlecht mit Rohdaten. Dieses Skript rechnet deshalb alles selbst und gibt eine kurze
Zusammenfassung aus (Markdown für die KI oder JSON für Skripte). Nur lesend: InfluxDB mit dem Grafana-Token
(kann nicht schreiben), Strompreis über die HA-API (input_number.strompreis, strompreis.yaml).

  python3 energie_bericht.py                      # letzte 7 vollen Tage (bis gestern)
  python3 energie_bericht.py --tage 1             # nur gestern
  python3 energie_bericht.py --bis 2026-01-31 --tage 14 --format json
  python3 energie_bericht.py --anweisung bericht_anweisung.md   # Anweisung + Daten = Eingabe für die KI (KI-Bericht)

Im HA-Container (ki_bericht.yaml, Ordner als /ki-tools gemountet): Token aus --token-datei, Preis per --preis.

Datenquellen: ha_langzeit (1-min-Mittel, unbegrenzt) für Zähler und Temperaturen, ha_roh (30 Tage, alle Werte) für
Grundlast, Klimaanlage und die Wärme der Wärmepumpe (Volumenstrom × Spreizung). Ältere Zeiträume → diese Teile fehlen.
"""
import argparse
import csv
import datetime as dt
import io
import json
import os
import statistics
import sys
import urllib.request
import zoneinfo

HOME = os.path.expanduser("~")
ENV = os.path.join(HOME, "homeserver/messdaten/.env")
HA_TOKEN = os.path.join(HOME, "homeassistant/.ha-token")
INFLUX = "http://localhost:8086"
HA = "http://localhost:8123"
TZ = zoneinfo.ZoneInfo("Europe/Berlin")
PREIS_STANDARD = 0.265
HEIZGRENZE = 16.0  # °C, für Heizgradtage (Wärme je Kelvin unter der Heizgrenze)

# Zähler (Tageswert = Stand am Tagesende − Stand am Vortag)
ZAEHLER = {
    "netzbezug": "Netzbezug",
    "einspeisung": "Einspeisung",
    "balkonkraftwerk_energie": "Balkonkraftwerk",
    "waermepumpe_stromverbrauch_dieses_jahr": "Wärmepumpe (Hersteller)",
    "waermepumpe_heizenergieverbrauch_dieses_jahr": "WP Heizen (Hersteller)",
    "waermepumpe_warmwasser_energieverbrauch_dieses_jahr": "WP Warmwasser (Hersteller)",
    "waermepumpe_messzange_energie": "Wärmepumpe (Messzange)",
    "klimaanlage_person1_energie": "Klimaanlage Person1",
    "strom_phase_a_bezug": "Phase A",
    "strom_phase_b_bezug": "Phase B",
    "strom_phase_c_bezug": "Phase C",
    "steckdose_schreibtisch_energie": "Schreibtisch",
    "waschmaschine_energie": "Waschmaschine",
    "steckdose_weihnachtsstern_energie": "Weihnachtsstern",
    "homeserver_energie": "Homeserver",
    "waermepumpe_kompressor_starts": "Kompressorstarts",
    "waermepumpe_kompressor_betriebsstunden": "Kompressorstunden",
    "waermepumpe_heizstab_stunden": "Heizstabstunden",
}
# Zähler, die um Mitternacht auf 0 gehen: Tageswert = Höchstwert des Tages
TAGESWERTE = {
    "waermepumpe_zirkulation_starts_heute": "Zirkulation Starts (Taste)",
    "waermepumpe_zirkulation_laufzeit_heute": "Zirkulation Minuten (Taste)",
    "waermepumpe_zirkulation_anlage_laufzeit_heute": "Zirkulation Stunden (laut Anlage)",
}
TEMPERATUREN = {
    "waermepumpe_aussentemperatur": "Außen",
    "wohnzimmer_temperatur": "Wohnzimmer",
    "bad_temperatur": "Bad",
    "schlafzimmer_temperatur": "Eltern",
    "person1_wohnzimmer_temperatur": "Person1",
    "person1_bett_temperatur": "Person1 Bett",
    "waermepumpe_heizkoerper_vorlauftemperatur": "Vorlauf Heizkörper",
    "waermepumpe_fussbodenheizung_vorlauftemperatur": "Vorlauf Fußboden",
    "waermepumpe_ww_speichertemperatur": "Warmwasser-Speicher",
}
EINSTELLUNGEN = (
    "waermepumpe_(heizkoerper|fussbodenheizung)_(steigung_der_heizkurve|verschiebung_der_heizkurve|"
    "normale_heiztemperatur|reduzierte_heiztemperatur|komfort_heiztemperatur)|waermepumpe_ww_(temperatur|hystereseschalter_ein)"
)


def env_wert(name):
    with open(ENV) as f:
        for zeile in f:
            if zeile.startswith(name + "="):
                return zeile.split("=", 1)[1].strip()
    sys.exit(f"{name} fehlt in {ENV}")


TOKEN = None


def flux(abfrage):
    """Flux-Abfrage → Liste von Zeilen (dict). Mehrere Tabellen/Kopfzeilen im CSV werden zusammengeführt."""
    req = urllib.request.Request(
        f"{INFLUX}/api/v2/query?org=zuhause", data=abfrage.encode(), method="POST",
        headers={"Authorization": f"Token {TOKEN}", "Content-Type": "application/vnd.flux", "Accept": "application/csv"})
    with urllib.request.urlopen(req, timeout=300) as r:
        text = r.read().decode()
    zeilen, kopf = [], None
    for z in csv.reader(io.StringIO(text)):
        if not z or not any(z):
            kopf = None
            continue
        if kopf is None or (len(z) > 1 and z[1] == "result"):
            kopf = z
            continue
        zeilen.append(dict(zip(kopf, z)))
    return zeilen


def rfc(t):
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tag_lokal(zeit_utc):
    return dt.datetime.fromisoformat(zeit_utc.replace("Z", "+00:00")).astimezone(TZ)


def regex(namen):
    return "^(" + "|".join(namen) + ")$"


KOPF = 'import "timezone"\noption location = timezone.location(name: "Europe/Berlin")\n'


def tageszaehler(start, ende):
    """Stand am Ende jedes Tages (Höchstwert), ab dem Vortag des Zeitraums."""
    q = KOPF + f'''from(bucket: "ha_langzeit")
  |> range(start: {rfc(start - dt.timedelta(days=1))}, stop: {rfc(ende)})
  |> filter(fn: (r) => r._field == "value" and r.entity_id =~ /{regex(list(ZAEHLER) + list(TAGESWERTE))}/)
  |> group(columns: ["entity_id"])
  |> aggregateWindow(every: 1d, fn: max, createEmpty: false, timeSrc: "_start")
  |> keep(columns: ["_time", "_value", "entity_id"])'''
    stand = {}
    for z in flux(q):
        stand.setdefault(z["entity_id"], {})[tag_lokal(z["_time"]).date()] = float(z["_value"])
    return stand


def tagesmittel(start, ende):
    """Tagesmittel der Temperaturen; Stundenmittel mit „letzter Wert gilt weiter“ (HA schreibt nur Änderungen)."""
    q = KOPF + f'''from(bucket: "ha_langzeit")
  |> range(start: {rfc(start - dt.timedelta(hours=6))}, stop: {rfc(ende)})
  |> filter(fn: (r) => r._field == "value" and r.entity_id =~ /{regex(TEMPERATUREN)}/)
  |> group(columns: ["entity_id"])
  |> aggregateWindow(every: 1h, fn: mean, createEmpty: true, timeSrc: "_start")
  |> fill(usePrevious: true)
  |> filter(fn: (r) => r._time >= {rfc(start)})
  |> aggregateWindow(every: 1d, fn: mean, createEmpty: false, timeSrc: "_start")
  |> keep(columns: ["_time", "_value", "entity_id"])'''
    werte = {}
    for z in flux(q):
        if z["_value"] != "":
            werte.setdefault(z["entity_id"], {})[tag_lokal(z["_time"]).date()] = float(z["_value"])
    return werte


def rohdaten(start, ende, namen, raster="1m"):
    """Zeitreihe aus ha_roh im festen Raster, letzter Wert gilt weiter → {zeit: {entity: wert}}."""
    q = f'''from(bucket: "ha_roh")
  |> range(start: {rfc(start - dt.timedelta(hours=2))}, stop: {rfc(ende)})
  |> filter(fn: (r) => r._field == "value" and r.entity_id =~ /{regex(namen)}/)
  |> group(columns: ["entity_id"])
  |> aggregateWindow(every: {raster}, fn: last, createEmpty: true, timeSrc: "_start")
  |> fill(usePrevious: true)
  |> filter(fn: (r) => r._time >= {rfc(start)})
  |> keep(columns: ["_time", "_value", "entity_id"])'''
    reihe = {}
    for z in flux(q):
        if z["_value"] != "":
            reihe.setdefault(z["_time"], {})[z["entity_id"]] = float(z["_value"])
    return reihe


def einstellungen(start, ende):
    """Änderungen an Heizkurven/Temperaturen der Wärmepumpe im Zeitraum (number.* in InfluxDB)."""
    q = f'''from(bucket: "ha_langzeit")
  |> range(start: {rfc(start - dt.timedelta(days=60))}, stop: {rfc(ende)})
  |> filter(fn: (r) => r._field == "value" and r.entity_id =~ /^({EINSTELLUNGEN})$/)
  |> group(columns: ["entity_id"])
  |> keep(columns: ["_time", "_value", "entity_id"])'''
    letzte, aenderungen, stand = {}, [], {}
    for z in sorted(flux(q), key=lambda z: z["_time"]):
        e, v, t = z["entity_id"], float(z["_value"]), tag_lokal(z["_time"])
        if e in letzte and v != letzte[e] and t >= start:
            aenderungen.append({"zeit": t.strftime("%d.%m. %H:%M"), "was": e.replace("waermepumpe_", ""), "von": letzte[e], "auf": v})
        letzte[e] = v
        stand[e.replace("waermepumpe_", "")] = v
    return aenderungen, stand


def strompreis(argument):
    if argument:
        return argument, "Aufruf"
    try:
        with open(HA_TOKEN) as f:
            ha = f.read().strip()
        req = urllib.request.Request(f"{HA}/api/states/input_number.strompreis", headers={"Authorization": f"Bearer {ha}"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return float(json.load(r)["state"]), "Home Assistant"
    except Exception:
        return PREIS_STANDARD, "Standardwert (HA nicht erreichbar)"


def runde(x, n=1):
    return None if x is None else round(x, n)


def bericht(start_tag, ende_tag, preis_arg=None):
    start = dt.datetime.combine(start_tag, dt.time(), TZ)
    ende = dt.datetime.combine(ende_tag + dt.timedelta(days=1), dt.time(), TZ)
    tage = [start_tag + dt.timedelta(days=i) for i in range((ende_tag - start_tag).days + 1)]
    preis, preis_quelle = strompreis(preis_arg)
    roh_ab = dt.datetime.now(TZ) - dt.timedelta(days=29, hours=12)

    stand = tageszaehler(start, ende)
    temp = tagesmittel(start, ende)
    aenderungen, einstellungen_jetzt = einstellungen(start, ende)

    tag = {d: {} for d in tage}
    for e in ZAEHLER:
        s = stand.get(e, {})
        for d in tage:
            vor = d - dt.timedelta(days=1)
            if d in s and vor in s and s[d] - s[vor] >= -0.01:
                tag[d][e] = s[d] - s[vor]
    for e in TAGESWERTE:
        for d in tage:
            if d in stand.get(e, {}):
                tag[d][e] = stand[e][d]
    for e in TEMPERATUREN:
        for d in tage:
            if d in temp.get(e, {}):
                tag[d]["t_" + e] = temp[e][d]

    # Hochaufgelöst (nur innerhalb der 30 Tage von ha_roh)
    hinweise = []
    r_start = max(start, roh_ab)
    if r_start < ende:
        reihe = rohdaten(r_start, ende, ["netzleistung_gesamt", "waermepumpe_messzange_leistung", "waermepumpe_wechselrichter_leistung",
                                         "klimaanlage_person1_leistung", "balkonkraftwerk_leistung", "steckdose_schreibtisch_leistung"])
        nacht, klima, letzte_p = {}, {}, 0.0
        for t in sorted(reihe):
            w, lt = reihe[t], tag_lokal(t)
            d = lt.date()
            if d not in tag:
                continue
            wp = w.get("waermepumpe_messzange_leistung", w.get("waermepumpe_wechselrichter_leistung"))
            p = w.get("klimaanlage_person1_leistung", 0.0)
            k = klima.setdefault(d, {"lauf": 0.0, "starts": 0, "n": 0})
            if "klimaanlage_person1_leistung" in w:
                k["n"] += 1
            if p > 60:
                k["lauf"] += 1 / 60
            if letzte_p < 40 and p > 150:
                k["starts"] += 1
            letzte_p = p
            if 2 <= lt.hour < 5 and "netzleistung_gesamt" in w and wp is not None:
                nacht.setdefault(d, []).append(w["netzleistung_gesamt"] + w.get("balkonkraftwerk_leistung", 0) - wp - p)
                nacht.setdefault(("pc", d), []).append(w.get("steckdose_schreibtisch_leistung", 0))
        for d in tage:
            if nacht.get(d):
                tag[d]["grundlast_w"] = statistics.median(nacht[d])
                tag[d]["pc_nachts_w"] = statistics.median(nacht[("pc", d)])
            if klima.get(d, {}).get("n", 0) >= 1200:  # mind. 20 h Daten
                tag[d]["klima_laufzeit_h"] = klima[d]["lauf"]
                tag[d]["klima_starts"] = klima[d]["starts"]

        # Wärme der Wärmepumpe: Volumenstrom × 1,163 × (Sekundärkreis-Vorlauf − Rücklauf); > 1,3 m³/h = Warmwasser
        wr = rohdaten(r_start, ende, ["waermepumpe_volumenstrom", "waermepumpe_sekundaerkreis_vorlauftemperatur",
                                      "waermepumpe_ruecklauftemperatur", "waermepumpe_wechselrichter_leistung"], raster="2m")
        waerme = {}
        for t in sorted(wr):
            w = wr[t]
            if not all(k in w for k in ("waermepumpe_volumenstrom", "waermepumpe_sekundaerkreis_vorlauftemperatur",
                                         "waermepumpe_ruecklauftemperatur", "waermepumpe_wechselrichter_leistung")):
                continue
            d = tag_lokal(t).date()
            if d not in tag:
                continue
            q = w["waermepumpe_volumenstrom"] * 1.163 * (w["waermepumpe_sekundaerkreis_vorlauftemperatur"] - w["waermepumpe_ruecklauftemperatur"]) / 30
            p = w["waermepumpe_wechselrichter_leistung"] / 1000 / 30
            ww = w["waermepumpe_volumenstrom"] > 1.3
            x = waerme.setdefault(d, {"q": 0, "p": 0, "q_ww": 0, "p_ww": 0, "n": 0})
            x["q"] += q
            x["p"] += p
            x["n"] += 1
            if ww:
                x["q_ww"] += q
                x["p_ww"] += p
        for d, x in waerme.items():
            if x["n"] >= 600 and x["p"] > 0.5:  # mindestens 20 h Daten
                tag[d]["wp_waerme_kwh"] = x["q"]
                tag[d]["wp_az"] = x["q"] / x["p"]
                if x["p"] - x["p_ww"] > 0.3:
                    tag[d]["wp_az_heizen"] = (x["q"] - x["q_ww"]) / (x["p"] - x["p_ww"])
                if x["p_ww"] > 0.2:
                    tag[d]["wp_az_ww"] = x["q_ww"] / x["p_ww"]
    if start < roh_ab:
        hinweise.append(f"Rohdaten nur ab {roh_ab:%d.%m.}: Grundlast, Klima-Laufzeit und Wärme/Arbeitszahl fehlen davor.")

    # Zusammenfassung über den Zeitraum
    def summe(k):
        v = [tag[d][k] for d in tage if k in tag[d]]
        return (sum(v), len(v)) if v else (None, 0)

    def mittel(k):
        v = [tag[d][k] for d in tage if k in tag[d]]
        return statistics.mean(v) if v else None

    def median(k):
        v = [tag[d][k] for d in tage if k in tag[d]]
        return statistics.median(v) if v else None

    n = len(tage)
    bezug, nb = summe("netzbezug")
    wp_kwh, _ = summe("waermepumpe_stromverbrauch_dieses_jahr")
    klima_kwh, _ = summe("klimaanlage_person1_energie")
    bkw, _ = summe("balkonkraftwerk_energie")
    einsp, _ = summe("einspeisung")
    waerme, nw = summe("wp_waerme_kwh")
    wp_strom_w = sum(tag[d]["wp_waerme_kwh"] / tag[d]["wp_az"] for d in tage if "wp_az" in tag[d]) if nw else None
    aussen = mittel("t_waermepumpe_aussentemperatur")
    hgt = sum(max(HEIZGRENZE - tag[d]["t_waermepumpe_aussentemperatur"], 0) for d in tage if "t_waermepumpe_aussentemperatur" in tag[d] and "wp_waerme_kwh" in tag[d])

    z = {
        "zeitraum": {"von": start_tag.isoformat(), "bis": ende_tag.isoformat(), "tage": n},
        "preis": {"strom_eur_kwh": preis, "quelle": preis_quelle},
        "strom": {
            "netzbezug_kwh": runde(bezug), "netzbezug_kwh_tag": runde(bezug / nb) if nb else None,
            "kosten_eur": runde(bezug * preis, 2) if bezug is not None else None,
            "kosten_eur_tag": runde(bezug * preis / nb, 2) if nb else None,
            "einspeisung_kwh": runde(einsp, 2),
            "balkonkraftwerk_kwh": runde(bkw, 2),
            "balkonkraftwerk_selbst_genutzt_kwh": runde(bkw - einsp, 2) if bkw is not None and einsp is not None else None,
            "grundlast_nachts_w": runde(median("grundlast_w"), 0),
            "pc_nachts_w": runde(mittel("pc_nachts_w"), 0),
            "geraete_kwh": {ZAEHLER[k]: runde(summe(k)[0], 2) for k in
                            ["waermepumpe_stromverbrauch_dieses_jahr", "klimaanlage_person1_energie", "steckdose_schreibtisch_energie",
                             "waschmaschine_energie", "steckdose_weihnachtsstern_energie", "homeserver_energie"] if summe(k)[0] is not None},
            "phasen_kwh": {ZAEHLER[k]: runde(summe(k)[0]) for k in ["strom_phase_a_bezug", "strom_phase_b_bezug", "strom_phase_c_bezug"]},
        },
        "waermepumpe": {
            "strom_kwh": runde(wp_kwh), "anteil_am_bezug_prozent": runde(100 * wp_kwh / bezug, 0) if wp_kwh and bezug else None,
            "kosten_eur": runde(wp_kwh * preis, 2) if wp_kwh is not None else None,
            "heizen_kwh": runde(summe("waermepumpe_heizenergieverbrauch_dieses_jahr")[0]),
            "warmwasser_kwh": runde(summe("waermepumpe_warmwasser_energieverbrauch_dieses_jahr")[0]),
            "waerme_kwh": runde(waerme, 0), "waerme_tage": nw,
            "arbeitszahl": runde(waerme / wp_strom_w, 2) if waerme and wp_strom_w else None,
            "arbeitszahl_heizen_mittel": runde(mittel("wp_az_heizen"), 2),
            "arbeitszahl_warmwasser_mittel": runde(mittel("wp_az_ww"), 2),
            "waerme_je_heizgradtag_kwh": runde(waerme / hgt, 2) if waerme and hgt > 1 else None,
            "aussen_mittel_c": runde(aussen),
            "kompressorstarts": runde(summe("waermepumpe_kompressor_starts")[0], 0),
            "kompressorstunden": runde(summe("waermepumpe_kompressor_betriebsstunden")[0], 0),
            "heizstabstunden": runde(summe("waermepumpe_heizstab_stunden")[0], 0),
            "vorlauf_heizkoerper_mittel_c": runde(mittel("t_waermepumpe_heizkoerper_vorlauftemperatur")),
            "vorlauf_fussboden_mittel_c": runde(mittel("t_waermepumpe_fussbodenheizung_vorlauftemperatur")),
            "zirkulation_taste_starts": runde(summe("waermepumpe_zirkulation_starts_heute")[0], 0),
            "zirkulation_taste_minuten": runde(summe("waermepumpe_zirkulation_laufzeit_heute")[0], 0),
            "zirkulation_anlage_stunden_tag": runde(mittel("waermepumpe_zirkulation_anlage_laufzeit_heute")),
            "einstellungen_jetzt": einstellungen_jetzt,
            "aenderungen": aenderungen,
        },
        "klimaanlage_person1": {
            "strom_kwh": runde(klima_kwh), "kosten_eur": runde(klima_kwh * preis, 2) if klima_kwh is not None else None,
            "laufzeit_h_tag": runde(mittel("klima_laufzeit_h")), "starts_tag": runde(mittel("klima_starts")),
            "zimmer_mittel_c": runde(mittel("t_person1_wohnzimmer_temperatur")),
            "bett_mittel_c": runde(mittel("t_person1_bett_temperatur")),
        },
        "raeume_mittel_c": {TEMPERATUREN[k]: runde(mittel("t_" + k)) for k in
                            ["wohnzimmer_temperatur", "bad_temperatur", "schlafzimmer_temperatur", "person1_wohnzimmer_temperatur"]},
        "tage": [{
            "tag": d.isoformat(),
            "aussen": runde(tag[d].get("t_waermepumpe_aussentemperatur")),
            "bezug": runde(tag[d].get("netzbezug")),
            "wp": runde(tag[d].get("waermepumpe_stromverbrauch_dieses_jahr")),
            "wp_waerme": runde(tag[d].get("wp_waerme_kwh"), 0),
            "az": runde(tag[d].get("wp_az"), 2),
            "klima": runde(tag[d].get("klimaanlage_person1_energie")),
            "grundlast_w": runde(tag[d].get("grundlast_w"), 0),
            "pc_nachts_w": runde(tag[d].get("pc_nachts_w"), 0),
            "starts": runde(tag[d].get("waermepumpe_kompressor_starts"), 0),
            "heizstab_h": runde(tag[d].get("waermepumpe_heizstab_stunden"), 1),
            "wohnzimmer": runde(tag[d].get("t_wohnzimmer_temperatur")),
            "bad": runde(tag[d].get("t_bad_temperatur")),
            "person1": runde(tag[d].get("t_person1_wohnzimmer_temperatur")),
        } for d in tage],
        "hinweise": hinweise,
    }
    return z


def zahl(x, einheit="", n=None):
    if x is None:
        return "–"
    if isinstance(x, float) and n is None and x.is_integer():
        n = 0
    s = (f"{x:.{n}f}" if n is not None else f"{x}").replace(".", ",")
    return s + (f" {einheit}" if einheit else "")


WOCHENTAG = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
STELLEN = {"wp_waerme": 0, "grundlast_w": 0, "pc_nachts_w": 0, "starts": 0, "az": 2}
KURZ = {
    "heizkoerper_steigung_der_heizkurve": "Heizkörper Neigung", "heizkoerper_verschiebung_der_heizkurve": "Heizkörper Niveau",
    "heizkoerper_normale_heiztemperatur": "Heizkörper normal °C", "heizkoerper_reduzierte_heiztemperatur": "Heizkörper reduziert °C",
    "heizkoerper_komfort_heiztemperatur": "Heizkörper Komfort °C",
    "fussbodenheizung_steigung_der_heizkurve": "Fußboden Neigung", "fussbodenheizung_verschiebung_der_heizkurve": "Fußboden Niveau",
    "fussbodenheizung_normale_heiztemperatur": "Fußboden normal °C", "fussbodenheizung_reduzierte_heiztemperatur": "Fußboden reduziert °C",
    "fussbodenheizung_komfort_heiztemperatur": "Fußboden Komfort °C",
    "ww_temperatur": "Warmwasser °C", "ww_hystereseschalter_ein": "Warmwasser Hysterese K",
}


def einstellungen_text(e):
    g = lambda k: zahl(e.get(k))
    return (f"Heizkörper Neigung {g('heizkoerper_steigung_der_heizkurve')} / Niveau {g('heizkoerper_verschiebung_der_heizkurve')}, "
            f"normal/reduziert/Komfort {g('heizkoerper_normale_heiztemperatur')}/{g('heizkoerper_reduzierte_heiztemperatur')}/"
            f"{g('heizkoerper_komfort_heiztemperatur')} °C; Fußboden Neigung {g('fussbodenheizung_steigung_der_heizkurve')} / "
            f"Niveau {g('fussbodenheizung_verschiebung_der_heizkurve')}, normal/reduziert/Komfort {g('fussbodenheizung_normale_heiztemperatur')}/"
            f"{g('fussbodenheizung_reduzierte_heiztemperatur')}/{g('fussbodenheizung_komfort_heiztemperatur')} °C; "
            f"Warmwasser {g('ww_temperatur')} °C, Hysterese {g('ww_hystereseschalter_ein')} K")


def gestern_abschnitt(z):
    """Letzter Tag gegen den Schnitt der Tage davor – fertig gerechnet, damit die KI nicht rechnen muss."""
    tage = z["tage"]
    if not tage:
        return []
    g, vor, preis = tage[-1], tage[:-1], z["preis"]["strom_eur_kwh"]
    d = dt.date.fromisoformat(g["tag"])

    def schnitt(k):
        v = [t[k] for t in vor if t.get(k) is not None]
        return sum(v) / len(v) if v else None

    kaelter = g.get("aussen") is not None and schnitt("aussen") is not None and g["aussen"] <= schnitt("aussen") - 1.0

    def zeile(name, k, einheit, n=1, euro=False, wertung=None, prozent=True, schwelle=0.0, klasse=None, raum=False):
        """Fertige Wertungen, weil das kleine Modell Zahlen nicht zuverlässig vergleicht:
        wertung "hoch_gut"/"niedrig_gut" → „→ besser/schlechter“ (nur ab `schwelle` Unterschied),
        klasse → „(mäßig/gut/sehr gut)“ hinter dem Wert, raum → „→ kühler/wärmer“ ab mehr als 1,0 °C."""
        x, m = g.get(k), schnitt(k)
        if x is None:
            return f"- {name}: keine Daten"
        txt = f"- {name}: {zahl(x, einheit, n)}"
        if klasse:
            txt += f" ({klasse(x)})"
        if euro:
            txt += f" = {zahl(x * preis, '€', 2)}"
        if m is not None:
            diff = round(x - m, n + 1)
            txt += f" (Schnitt der {len(vor)} Tage davor {zahl(m, einheit, 1 if k == 'starts' else n)}; "
            if abs(diff) < 0.5 * 10 ** -n:
                txt += "gleich)"
            else:
                pct = f", {diff / m * 100:+.0f} %".replace(".", ",") if prozent and abs(m) > 0.01 else ""
                txt += f"{'mehr' if diff > 0 else 'weniger'}: {zahl(abs(round(diff, n)), einheit, n)}{pct})"
                if wertung and abs(diff) >= schwelle:
                    besser = (diff > 0) == (wertung == "hoch_gut")
                    if not besser and k == "az" and kaelter:
                        txt += " → wegen der Kälte niedriger (normal)"  # bei Kälte sinkt die Arbeitszahl immer
                    else:
                        txt += " → " + ("besser" if besser else "schlechter")
                if raum and abs(diff) > 1.0:
                    txt += " → " + ("wärmer" if diff > 0 else "kühler")
        return txt

    zeilen = [f"## Gestern ({WOCHENTAG[d.weekday()]} {d:%d.%m.%Y}) im Vergleich" if vor else f"## {WOCHENTAG[d.weekday()]} {d:%d.%m.%Y}",
              zeile("Netzbezug", "bezug", "kWh", euro=True),
              zeile("Wärmepumpe Strom", "wp", "kWh", euro=True),
              zeile("Wärmepumpe Arbeitszahl", "az", "", 2, wertung="hoch_gut", schwelle=0.2,
                    klasse=lambda x: "mäßig" if x < 3.0 else "gut" if x < 4.0 else "sehr gut"),
              zeile("Wärmepumpe erzeugte Wärme", "wp_waerme", "kWh", 0),
              zeile("Außentemperatur Tagesmittel", "aussen", "°C", prozent=False),
              zeile("Klimaanlage Person1", "klima", "kWh", euro=True),
              zeile("Grundlast nachts 2–5 Uhr", "grundlast_w", "W", 0, wertung="niedrig_gut", schwelle=20),
              zeile("PC-Steckdose nachts", "pc_nachts_w", "W", 0, prozent=False),
              zeile("Kompressorstarts", "starts", "", 0, wertung="niedrig_gut", prozent=False, schwelle=2),
              zeile("Wohnzimmer", "wohnzimmer", "°C", prozent=False, raum=True),
              zeile("Bad", "bad", "°C", prozent=False, raum=True),
              zeile("Person1s Zimmer", "person1", "°C", prozent=False, raum=True),
              ""]
    # Fertige Sätze, die Home Assistant (ki_bericht.yaml) selbst an den KI-Text hängt – die KI schreibt sie nicht.
    raeume = []
    for name, k in [("im Wohnzimmer", "wohnzimmer"), ("im Bad", "bad"), ("in Person1s Zimmer", "person1")]:
        x, m = g.get(k), schnitt(k)
        if x is not None and m is not None and abs(round(x - m, 2)) > 1.0:
            raeume.append(f"{name[0].upper() + name[1:]} war es mit {zahl(x, '°C', 1)} {'wärmer' if x > m else 'kühler'} "
                          f"als sonst ({zahl(m, '°C', 1)}).")
    if raeume:
        zeilen += ["## Auffällige Räume"] + [f"- {r}" for r in raeume] + [""]
    tipps = hinweise_gestern(g, schnitt, preis, kaelter)
    if tipps:
        zeilen += ["## Hinweise"] + [f"- {t}" for t in tipps] + [""]
    return zeilen


def hinweise_gestern(g, schnitt, preis, kaelter):
    """Fertige Tipp-Sätze, nur wenn die Bedingung erfüllt ist; wichtigster zuerst. Home Assistant hängt den ersten
    wörtlich an den KI-Text (ki_bericht.yaml), der Klima-Tipp kommt deshalb zuletzt."""
    t = []
    if (g.get("heizstab_h") or 0) > 0:
        t.append(f"Hinweis für Person3: Der Heizstab der Wärmepumpe ist gestern {zahl(g['heizstab_h'], 'Stunden')} gelaufen. "
                 "Er braucht etwa dreimal so viel Strom für dieselbe Wärme, ein Blick in die Hersteller-App lohnt sich.")
    if g.get("az") is not None and g["az"] < 3.0 and (g.get("aussen") or -99) > 5.0:
        t.append(f"Hinweis für Person3: Die Arbeitszahl war bei {zahl(g['aussen'], '°C')} außen nur {zahl(g['az'], n=2)}, "
                 "bei dieser Temperatur sind über 4 üblich. Vielleicht lohnt ein Blick auf die Heizkurve.")
    if (g.get("starts") or 0) > 6:
        m = schnitt("starts")
        t.append(f"Hinweis für Person3: Der Kompressor ist gestern {zahl(g['starts'], n=0)}-mal angesprungen"
                 + (f" (sonst etwa {zahl(m, n=0)}-mal)" if m is not None else "")
                 + ". Viele kurze Laufzeiten kosten Wirkungsgrad.")
    pc = g.get("pc_nachts_w") or 0
    if pc > 100:
        t.append(f"Der PC an Person1s Schreibtisch lief nachts mit {zahl(pc, 'W', 0)}. Eine ganze Nacht (8 Stunden) "
                 f"kostet so etwa {zahl(pc * 8 / 1000 * preis, '€', 2)}.")
    elif pc > 20:
        t.append(f"Person1s Schreibtisch zog nachts im Bereitschaftsbetrieb {zahl(pc, 'W', 0)}. Über ein Jahr sind das etwa "
                 f"{zahl(pc * 8760 / 1000 * preis, '€', 0)}, eine abschaltbare Steckdosenleiste spart das.")
    if (g.get("grundlast_w") or 0) - pc > 300:  # ohne PC, sonst erklärt der PC-Hinweis die Grundlast
        m = schnitt("grundlast_w")
        t.append(f"Nachts lag die Grundlast bei {zahl(g['grundlast_w'], 'W', 0)}"
                 + (f" (sonst etwa {zahl(m, 'W', 0)})" if m is not None else "")
                 + ". Vielleicht ist ein Gerät angeblieben.")
    m = schnitt("klima")
    if g.get("klima") is not None and m and g["klima"] > 1.2 * m:
        t.append("Die Klimaanlage lief mehr als sonst: Die Zimmertür zu lassen hilft, die Wärme zu halten.")
    return t


def wochen_text(z):
    """Wochenbericht als fertiger, vorlesbarer Text: letzte 7 Tage gegen die 7 davor (braucht --tage 14).
    Ganz ohne KI – feste Sätze, damit keine Zahl erfunden wird; kommt auch, wenn der KI-Rechner aus ist."""
    tage, preis = z["tage"], z["preis"]["strom_eur_kwh"]
    if len(tage) < 14:
        return "Für den Wochenbericht fehlen Daten (braucht 14 Tage)."
    vor, wo = tage[-14:-7], tage[-7:]
    d0, d1 = dt.date.fromisoformat(wo[0]["tag"]), dt.date.fromisoformat(wo[-1]["tag"])
    kom = lambda x, n=1: f"{x:.{n}f}".replace(".", ",")
    euro = lambda kwh: kom(kwh * preis, 2) + " €"

    def summe(t, k):
        v = [x[k] for x in t if x.get(k) is not None]
        return sum(v) if len(v) >= 6 else None  # höchstens ein Tag darf fehlen

    def mittel(t, k):
        v = [x[k] for x in t if x.get(k) is not None]
        return sum(v) / len(v) if len(v) >= 5 else None

    def median(t, k):
        v = sorted(x[k] for x in t if x.get(k) is not None)
        return v[len(v) // 2] if len(v) >= 4 else None

    def hgt(t):  # Heizgradtage: wie kalt die Woche war
        v = [max(HEIZGRENZE - x["aussen"], 0) for x in t if x.get("aussen") is not None]
        return sum(v) * 7 / len(v) if len(v) >= 5 else None

    def az(t):
        q = [(x["wp_waerme"], x["wp_waerme"] / x["az"]) for x in t if x.get("az") and x.get("wp_waerme")]
        return sum(a for a, _ in q) / sum(b for _, b in q) if len(q) >= 4 else None

    s, hinweise = [], []
    b1, b0 = summe(wo, "bezug"), summe(vor, "bezug")
    if b1 is None:
        return "Für den Wochenbericht fehlen Daten vom Stromzähler."
    satz = f"Letzte Woche ({WOCHENTAG[d0.weekday()]} {d0:%d.%m.} bis {WOCHENTAG[d1.weekday()]} {d1:%d.%m.}) kostete der Strom aus dem Netz {euro(b1)}"
    if b0:
        diff = (b1 - b0) * preis
        satz += (f", {kom(abs(diff), 2)} € {'mehr' if diff > 0 else 'weniger'} als in der Woche davor "
                 f"({(b1 / b0 - 1) * 100:+.0f} %)".replace(".", ",")) if abs(diff) >= 0.5 else ", etwa so viel wie in der Woche davor"
    s.append(satz + ".")
    a1, a0 = mittel(wo, "aussen"), mittel(vor, "aussen")
    if a1 is not None and a0 is not None:
        s.append(f"Draußen waren es im Mittel {kom(a1)} Grad, {kom(abs(a1 - a0))} Grad {'wärmer' if a1 > a0 else 'kälter'} als in der Vorwoche."
                 if abs(a1 - a0) >= 0.5 else f"Draußen war es ähnlich kalt wie in der Vorwoche ({kom(a1)} Grad).")
    w1, w0, h1, h0 = summe(wo, "wp"), summe(vor, "wp"), hgt(wo), hgt(vor)
    norm = None
    if w1 is not None:
        satz = f"Die Wärmepumpe brauchte {kom(w1, 0)} kWh für {euro(w1)}"
        if w0 and h1 and h0 and h1 > 15 and h0 > 15:
            norm = (w1 / h1) / (w0 / h0) - 1
            satz += (f"; auf die Außentemperatur umgerechnet {abs(norm) * 100:.0f} % {'mehr' if norm > 0 else 'weniger'} als in der Vorwoche"
                     if abs(norm) >= 0.03 else "; auf die Außentemperatur umgerechnet so viel wie in der Vorwoche")
        s.append(satz + ".")
    z1, z0 = az(wo), az(vor)
    if z1:
        s.append(f"Ihre Arbeitszahl lag im Schnitt bei {kom(z1)}" + (f" (Vorwoche {kom(z0)})." if z0 else "."))
    k1, k0 = summe(wo, "klima"), summe(vor, "klima")
    if k1:
        s.append(f"Die Klimaanlage in Person1s Zimmer kostete {euro(k1)}" + (f" (Vorwoche {euro(k0)})." if k0 else "."))
    g1, g0 = median(wo, "grundlast_w"), median(vor, "grundlast_w")
    if g1:
        s.append(f"Die Grundlast nachts lag bei {g1:.0f} Watt" + (f" (Vorwoche {g0:.0f} Watt)." if g0 else "."))

    # Hinweise: fest, nur wenn die Bedingung erfüllt ist; der erste kommt in den Bericht
    tage_wo = {dt.date.fromisoformat(x["tag"]).strftime("%d.%m.") for x in wo}
    aend = [a for a in z["waermepumpe"]["aenderungen"] if a["zeit"][:6] in tage_wo]
    if aend:
        txt = "; ".join(f"{KURZ.get(a['was'], a['was'])} {zahl(a['von'])} auf {zahl(a['auf'])}".replace(" °C", "") for a in aend[:3])
        hinweise.append(f"Hinweis für Person3: In der Woche wurde an der Heizung geändert ({txt})."
                        + (f" Auf die Außentemperatur umgerechnet brauchte die Wärmepumpe in dieser Woche {abs(norm) * 100:.0f} % "
                           f"{'mehr' if norm > 0 else 'weniger'} Strom als in der Vorwoche." if norm is not None and abs(norm) >= 0.03 else ""))
    elif norm is not None and norm >= 0.10:
        hinweise.append(f"Hinweis für Person3: Die Wärmepumpe brauchte bei gleicher Kälte {norm * 100:.0f} % mehr Strom als in der Vorwoche, "
                        "ohne dass an den Einstellungen etwas geändert wurde. Vielleicht lohnt ein Blick in die Hersteller-App.")
    if g1 and (g1 > 300 or (g0 and g1 - g0 > 40)):
        hinweise.append(f"Die Grundlast nachts ist mit {g1:.0f} Watt hoch. Jedes Watt rund um die Uhr kostet etwa "
                        f"{kom(8.76 * preis, 2)} € im Jahr, die Seite Energie → Grundlast hilft beim Suchen.")
    pc = [x["pc_nachts_w"] for x in wo if x.get("pc_nachts_w") is not None]
    if sum(1 for w in pc if w > 20) >= 3:
        m = sorted(pc)[len(pc) // 2]
        hinweise.append(f"Person1s Schreibtisch zog in {sum(1 for w in pc if w > 20)} Nächten Strom (im Mittel {m:.0f} Watt). "
                        "PC und Bildschirm nachts ganz ausschalten spart das.")
    if k1 and k0 and k1 > 1.2 * k0:
        hinweise.append("Die Klimaanlage lief mehr als in der Vorwoche: Die Zimmertür zu lassen hilft, die Wärme zu halten.")
    return " ".join(s + hinweise[:1])


def markdown(z):
    s, w, k = z["strom"], z["waermepumpe"], z["klimaanlage_person1"]
    zr = z["zeitraum"]
    v = dt.date.fromisoformat(zr["von"]).strftime("%d.%m.%Y")
    b = dt.date.fromisoformat(zr["bis"]).strftime("%d.%m.%Y")
    zeilen = [
        f"# Energie-Bericht {v} – {b} ({zr['tage']} {'Tag' if zr['tage'] == 1 else 'Tage'})",
        f"Strompreis {zahl(z['preis']['strom_eur_kwh'], '€/kWh')} ({z['preis']['quelle']}). Haus: Wärmepumpe "
        "(Fußbodenheizung und Heizkörper), Klimaanlage nur in einem Zimmer, Balkonkraftwerk ≤ 800 W; "
        "Wärmepumpe: keine Automatik, nur Vorschläge (Person3 stellt ein).",
        "",
    ] + gestern_abschnitt(z) + [
        "## Strom (ganzer Zeitraum)",
        f"- Netzbezug {zahl(s['netzbezug_kwh'], 'kWh')} ({zahl(s['netzbezug_kwh_tag'], 'kWh/Tag')}), Kosten {zahl(s['kosten_eur'], '€', 2)} "
        f"({zahl(s['kosten_eur_tag'], '€/Tag', 2)})",
        f"- Balkonkraftwerk {zahl(s['balkonkraftwerk_kwh'], 'kWh')}, davon eingespeist {zahl(s['einspeisung_kwh'], 'kWh')}",
        f"- Grundlast nachts 2–5 Uhr (ohne Wärmepumpe/Klima, Median der Nächte): {zahl(s['grundlast_nachts_w'], 'W', 0)}; "
        f"PC-Steckdose nachts im Mittel {zahl(s['pc_nachts_w'], 'W', 0)}",
        "- Geräte: " + ", ".join(f"{n} {zahl(x, 'kWh')}" for n, x in s["geraete_kwh"].items()),
        "- Phasen: " + ", ".join(f"{n} {zahl(x, 'kWh')}" for n, x in s["phasen_kwh"].items()),
        "",
        "## Wärmepumpe",
        f"- Strom {zahl(w['strom_kwh'], 'kWh')} = {zahl(w['anteil_am_bezug_prozent'], '%', 0)} des Netzbezugs, {zahl(w['kosten_eur'], '€', 2)} "
        f"(Heizen {zahl(w['heizen_kwh'], 'kWh')}, Warmwasser {zahl(w['warmwasser_kwh'], 'kWh')})",
        f"- Wärme {zahl(w['waerme_kwh'], 'kWh', 0)} ({w['waerme_tage']} Tage), Arbeitszahl {zahl(w['arbeitszahl'], n=2)} "
        f"(Heizen {zahl(w['arbeitszahl_heizen_mittel'], n=2)}, Warmwasser {zahl(w['arbeitszahl_warmwasser_mittel'], n=2)}), "
        f"Wärme je Heizgradtag (16 °C) {zahl(w['waerme_je_heizgradtag_kwh'], 'kWh', 2)}",
        f"- Außen im Mittel {zahl(w['aussen_mittel_c'], '°C')}; Vorlauf Heizkörper {zahl(w['vorlauf_heizkoerper_mittel_c'], '°C')}, "
        f"Fußboden {zahl(w['vorlauf_fussboden_mittel_c'], '°C')}",
        f"- Kompressor {zahl(w['kompressorstarts'], 'Starts', 0)}, {zahl(w['kompressorstunden'], 'h', 0)}; Heizstab {zahl(w['heizstabstunden'], 'h', 0)}",
        f"- Zirkulation: Taste {zahl(w['zirkulation_taste_starts'], '×', 0)} / {zahl(w['zirkulation_taste_minuten'], 'min', 0)}, "
        f"Zeitprogramm der Anlage {zahl(w['zirkulation_anlage_stunden_tag'], 'h/Tag')}",
        "- Einstellungen jetzt: " + einstellungen_text(w["einstellungen_jetzt"]),
    ]
    if w["aenderungen"]:
        zeilen.append("- Änderungen im Zeitraum: " + "; ".join(
            f"{a['zeit']} {KURZ.get(a['was'], a['was'])} {zahl(a['von'])} → {zahl(a['auf'])}" for a in w["aenderungen"]))
    zeilen += [
        "",
        "## Klimaanlage Person1",
        f"- {zahl(k['strom_kwh'], 'kWh')} ({zahl(k['kosten_eur'], '€', 2)}), Laufzeit {zahl(k['laufzeit_h_tag'], 'h/Tag')}, "
        f"{zahl(k['starts_tag'], 'Starts/Tag')}; Zimmer {zahl(k['zimmer_mittel_c'], '°C')}, Bett-Seite {zahl(k['bett_mittel_c'], '°C')}",
        "",
        "## Räume (Mittel)",
        "- " + ", ".join(f"{n} {zahl(x, '°C')}" for n, x in z["raeume_mittel_c"].items()),
        "",
        "## Tage",
        "| Tag | Außen °C | Bezug kWh | WP kWh | Wärme kWh | AZ | Klima kWh | Grundlast W | PC nachts W | Starts | WZ °C | Bad °C | Person1 °C |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for t in z["tage"]:
        d = dt.date.fromisoformat(t["tag"])
        zeilen.append("| " + " | ".join([f"{WOCHENTAG[d.weekday()]} {d:%d.%m.}"] + [zahl(t[k], n=STELLEN.get(k)) for k in
                      ["aussen", "bezug", "wp", "wp_waerme", "az", "klima", "grundlast_w", "pc_nachts_w", "starts", "wohnzimmer", "bad", "person1"]]) + " |")
    for h in z["hinweise"]:
        zeilen.append(f"\nDatenhinweis: {h}")
    return "\n".join(zeilen)


def main():
    global TOKEN
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bis", help="letzter Tag (JJJJ-MM-TT), Standard gestern")
    ap.add_argument("--tage", type=int, default=7, help="Anzahl Tage (Standard 7)")
    ap.add_argument("--format", choices=["markdown", "json", "woche"], default="markdown",
                    help="woche = fertiger Wochenbericht als Text (mit --tage 14)")
    ap.add_argument("--preis", type=float, help="Strompreis €/kWh (sonst aus Home Assistant)")
    ap.add_argument("--token-datei", help="Datei mit dem InfluxDB-Lese-Token (sonst INFLUX_GRAFANA_TOKEN aus messdaten/.env)")
    ap.add_argument("--anweisung", help="Markdown-Datei, die vor den Bericht gestellt wird (Anweisung an die KI)")
    a = ap.parse_args()
    if a.token_datei:
        with open(a.token_datei) as f:
            TOKEN = f.read().strip()
    else:
        TOKEN = os.environ.get("INFLUX_TOKEN") or env_wert("INFLUX_GRAFANA_TOKEN")
    bis = dt.date.fromisoformat(a.bis) if a.bis else dt.datetime.now(TZ).date() - dt.timedelta(days=1)
    z = bericht(bis - dt.timedelta(days=a.tage - 1), bis, a.preis)
    text = (json.dumps(z, ensure_ascii=False, indent=1) if a.format == "json" else
            wochen_text(z) if a.format == "woche" else markdown(z))
    if a.anweisung:
        with open(a.anweisung) as f:
            text = f.read().strip() + "\n\n---\n\n" + text
    print(text)


if __name__ == "__main__":
    main()
