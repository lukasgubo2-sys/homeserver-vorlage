#!/usr/bin/env python3
"""Lädt ein Shelly-Skript auf ein Gerät: legt es an (oder überschreibt es mit gleichem Namen).
Autostart bleibt aus (Home Assistant startet/stoppt es per Script.Start / Script.Stop).

    python3 shelly_skript_hochladen.py 192.168.1.50 puls homeassistant/config/licht/esszimmerlampe_puls.js
"""
import json
import sys
import urllib.request


def rpc(ip, methode, **param):
    req = urllib.request.Request(f"http://{ip}/rpc/{methode}", data=json.dumps(param).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def main():
    ip, name, datei = sys.argv[1:4]
    code = open(datei, encoding="utf-8").read()
    vorhanden = {s["name"]: s for s in rpc(ip, "Script.List")["scripts"]}
    if name in vorhanden:
        sid = vorhanden[name]["id"]
        if vorhanden[name].get("running"):
            rpc(ip, "Script.Stop", id=sid)
    else:
        sid = rpc(ip, "Script.Create", name=name)["id"]
    teil = 1024  # PutCode in Stücken (Größenbegrenzung je Aufruf)
    for i in range(0, len(code), teil):
        rpc(ip, "Script.PutCode", id=sid, code=code[i:i + teil], append=i > 0)
    rpc(ip, "Script.SetConfig", id=sid, config={"enable": False})
    print(f"Skript '{name}' hat id {sid}")


if __name__ == "__main__":
    main()
