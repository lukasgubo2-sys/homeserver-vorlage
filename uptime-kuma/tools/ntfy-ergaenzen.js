// Zweiter Meldeweg: Fällt Home Assistant aus, meldet Uptime Kuma das direkt über ntfy.sh (sonst laufen alle Meldungen
// über Home Assistant und kämen gerade dann nicht an). Kann mehrfach laufen. Aufruf (aus uptime-kuma/):
//   docker cp tools/ntfy-ergaenzen.js uptime-kuma:/tmp/ && docker exec -e KUMA_USER=admin -e KUMA_PASS=... \
//     -e NTFY_THEMA="$(cat .ntfy-thema)" uptime-kuma node /tmp/ntfy-ergaenzen.js
const { io } = require("/app/node_modules/socket.io-client");
const { KUMA_USER, KUMA_PASS, NTFY_THEMA } = process.env;
const NAME = "Handy (direkt über ntfy)";

const socket = io("http://localhost:3001", { transports: ["websocket"] });
const call = (event, ...args) =>
    new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error(`${event}: keine Antwort`)), 20000);
        socket.emit(event, ...args, (res) => {
            clearTimeout(timer);
            if (res && res.ok === false) reject(new Error(`${event}: ${res.msg}`));
            else resolve(res);
        });
    });
const liste = (event) => new Promise((r) => socket.once(event, r));

(async () => {
    await new Promise((r) => socket.on("connect", () => r()));
    await new Promise((r) => setTimeout(r, 1500));   // Kuma nimmt die Anmeldung erst kurz nach dem Verbinden an
    const monitorList = liste("monitorList");
    const notificationList = liste("notificationList");
    await call("login", { username: KUMA_USER, password: KUMA_PASS, token: "" });

    const alt = (await notificationList).find((n) => n.name === NAME);
    const notif = await call("addNotification", {
        name: NAME, type: "ntfy", isDefault: false, applyExisting: false,
        ntfyserverurl: "https://ntfy.sh", ntfytopic: NTFY_THEMA, ntfyPriority: 4, ntfyPriorityDown: 5,
        ntfyAuthenticationMethod: "none", ntfyUseTemplate: true,
        ntfyCustomTitle: "{% if status contains 'Down' %}{{ name }} antwortet nicht{% else %}{{ name }} läuft wieder{% endif %}",
        ntfyCustomMessage: "{% if status contains 'Down' %}Seit etwa 3 Minuten. Solange kommen auch keine anderen Warnungen vom Haus an.{% else %}Warnungen vom Haus kommen wieder an.{% endif %}",
    }, alt ? alt.id : null);
    console.log("Benachrichtigung", notif.id);

    const ha = Object.values(await monitorList).find((m) => m.name === "Home Assistant");
    const { monitor } = await call("getMonitor", ha.id);
    // nur noch ntfy: über Home Assistant kann Home Assistant seinen eigenen Ausfall nicht melden
    await call("editMonitor", { ...monitor, notificationIDList: { [notif.id]: true } });
    console.log("Monitor umgestellt:", ha.name);
    socket.close();
})().catch((e) => { console.error("FEHLER:", e.message); process.exit(1); });
