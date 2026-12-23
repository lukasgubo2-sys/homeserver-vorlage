"""Homeserver-Backup: kopiert /h (= /home/__BENUTZER__; nur gelesen, eingebunden beschreibbar wegen SQLite-WAL) nach /out.
SQLite-Datenbanken werden per Online-Backup konsistent kopiert, Caches/Medien ausgelassen."""
import fnmatch, os, shutil, sqlite3, sys, json

H = "/h"
OUT = "/out"
UID = int(sys.argv[1]); GID = int(sys.argv[2])

# relativ zu /h/homeserver: komplett auslassen
AUSLASSEN = [
    "esphome/cache", "esphome/config/.esphome/build", "esphome/config/.esphome/pio_components",
    "music-assistant/data/.cache", "immich/model-cache", "immich/postgres",   # Immich-DB kommt als Dump
    "jdownloader/clamdb", "jellyfin/cache",
    "homeassistant/config/.cache", "homeassistant/config/backups", "homeassistant/config/tts",
    "messdaten/influxdb/data",                                                 # kommt als influx backup
]
MUSTER_AUS = ["*.db-wal", "*.db-shm", "*.sqlite-wal", "*.sqlite-shm", "__pycache__", "*.log", "*.log.*"]

stats = {"dateien": 0, "bytes": 0, "sqlite": [], "fehler": []}

def ist_sqlite(p):
    try:
        with open(p, "rb") as f:
            return f.read(16) == b"SQLite format 3\x00"
    except Exception:
        return False

def kopiere_datei(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if ist_sqlite(src):
        try:
            q = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=5)
            art = "backup"
            try:
                # Hält das Programm die Datenbank exklusiv (z. B. Music Assistant), würde
                # backup() endlos warten -> vorher kurz lesen; gesperrt -> ohne Sperre lesen.
                q.execute("SELECT count(*) FROM sqlite_master").fetchone()
            except sqlite3.OperationalError:
                q.close()
                q = sqlite3.connect(f"file:{src}?immutable=1", uri=True)
                art = "ohne Sperre"
            z = sqlite3.connect(dst)
            q.backup(z)
            ok = z.execute("PRAGMA quick_check").fetchone()[0]
            z.close(); q.close()
            stats["sqlite"].append((os.path.relpath(src, H), ok, art))
        except Exception as e:  # z. B. gesperrt -> normale Kopie
            stats["fehler"].append(f"sqlite {src}: {e}")
            shutil.copy2(src, dst)
    else:
        shutil.copy2(src, dst, follow_symlinks=False)
    stats["dateien"] += 1
    stats["bytes"] += os.path.getsize(dst) if not os.path.islink(dst) else 0

def kopiere_baum(src_root, dst_root, auslassen=()):
    for wurzel, ordner, dateien in os.walk(src_root):
        rel = os.path.relpath(wurzel, src_root)
        ordner[:] = [o for o in ordner
                     if os.path.normpath(os.path.join(rel, o)) not in auslassen
                     and not any(fnmatch.fnmatch(o, m) for m in MUSTER_AUS)]
        for d in dateien:
            if any(fnmatch.fnmatch(d, m) for m in MUSTER_AUS):
                continue
            s = os.path.join(wurzel, d)
            z = os.path.join(dst_root, rel, d)
            try:
                if os.path.islink(s):
                    os.makedirs(os.path.dirname(z), exist_ok=True)
                    os.symlink(os.readlink(s), z)
                elif os.path.isfile(s):
                    kopiere_datei(s, z)
            except Exception as e:
                stats["fehler"].append(f"{s}: {e}")

# 1) homeserver
kopiere_baum(f"{H}/homeserver", f"{OUT}/homeserver", set(AUSLASSEN))

# 2) Systemeinstellungen außerhalb des Repos
for rel in [".config/systemd/user", ".config/wireplumber", ".config/autostart", ".ssh",
            "archiv"]:
    if os.path.exists(f"{H}/{rel}"):
        kopiere_baum(f"{H}/{rel}", f"{OUT}/home/{rel}")
for rel in [".gitconfig", ".bashrc", ".bash_profile"]:
    if os.path.exists(f"{H}/{rel}"):
        kopiere_datei(f"{H}/{rel}", f"{OUT}/home/{rel}")
# Symlinks im Home (~/homeassistant -> homeserver/homeassistant usw.)
links = {n: os.readlink(f"{H}/{n}") for n in os.listdir(H) if os.path.islink(f"{H}/{n}")}

# 3) neuester Immich-Datenbank-Dump
bk = f"{H}/fotos/immich/backups"
if os.path.isdir(bk):
    dumps = sorted(f for f in os.listdir(bk) if f.endswith(".sql.gz"))
    if dumps:
        kopiere_datei(f"{bk}/{dumps[-1]}", f"{OUT}/datenbanken/immich/{dumps[-1]}")

json.dump({"symlinks_im_home": links, **stats}, open(f"{OUT}/sicherung-info.json", "w"), indent=1, ensure_ascii=False)
for wurzel, ordner, dateien in os.walk(OUT):
    for n in ordner + dateien:
        try: os.lchown(os.path.join(wurzel, n), UID, GID)
        except Exception: pass
os.lchown(OUT, UID, GID)
print("Dateien", stats["dateien"], "MB", round(stats["bytes"] / 1e6))
print("SQLite", len(stats["sqlite"]), "nicht ok:", [s for s in stats["sqlite"] if s[1] != "ok"])
print("Fehler", len(stats["fehler"])); print("\n".join(stats["fehler"][:15]))
