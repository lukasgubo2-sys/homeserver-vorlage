// Läuft AUF der Lampe (Esszimmerlampe) als Shelly-Skript "puls".
// Lässt die Lampe langsam pulsieren ("atmen"): zwischen der Helligkeit beim Start und 1 %.
// Farbe/Helligkeit stellt Home Assistant vorher ein (lampensignal.yaml, script.esszimmerlampe_puls),
// danach nur noch Script.Start / Script.Stop. Wird die Lampe ausgeschaltet, beendet sich das Skript selbst.
// Hochladen: python3 homeassistant/tools/shelly_skript_hochladen.py <IP> puls homeassistant/config/licht/esszimmerlampe_puls.js

let ZEIT = 1.2;   // Sekunden je Richtung (ein Atemzug = 2 × ZEIT)
let TIEF = 1;     // Prozent im dunklen Moment

let start = Shelly.getComponentStatus("rgbcct", 0);
let hoch = (start && start.brightness > TIEF) ? start.brightness : 60;
let hell = false;

function schritt() {
  let st = Shelly.getComponentStatus("rgbcct", 0);
  if (!st || !st.output) {
    // jemand hat ausgeschaltet -> nicht wieder einschalten
    Shelly.call("Script.Stop", {id: Shelly.getCurrentScriptId()});
    return;
  }
  Shelly.call("RGBCCT.Set", {id: 0, brightness: hell ? hoch : TIEF, transition_duration: ZEIT});
  hell = !hell;
}

schritt();
Timer.set(ZEIT * 1000 + 100, true, schritt);
