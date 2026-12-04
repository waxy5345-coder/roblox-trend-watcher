#!/usr/bin/env python3
"""
Roblox Trend Watcher - version cloud (GitHub Actions + notifications ntfy sur telephone).

Tourne toutes les 15 minutes sur les serveurs de GitHub, meme quand ton PC est eteint.
Variables d'environnement :
  NTFY_TOPIC   nom secret du canal ntfy (mis dans les "secrets" GitHub)
  NTFY_SERVER  serveur ntfy (par defaut https://ntfy.sh)
  DRY_RUN=1    affiche les notifications au lieu de les envoyer (pour tester)
  TEST_NOTIF=1 envoie juste une notification de test et s'arrete
"""
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone

# ---------------- REGLAGES (modifie-les comme tu veux) ----------------
TRES_RECENT_MAX_JOURS = 7         # URGENT : jeu de moins de X jours...
TRES_RECENT_MIN_JOUEURS = 2500    # ...qui depasse deja ce nombre de joueurs
APPARITION_MIN_JOUEURS = 5000     # URGENT : jeu qui debarque d'un coup dans les classements
APPARITION_MAX_JOURS = 90         # ...seulement s'il a moins de X jours (les vieux jeux font du yoyo)
NOUVEAU_JEU_MAX_JOURS = 21        # jeu recent...
NOUVEAU_JEU_MIN_JOUEURS = 10000   # ...qui cartonne
CROISSANCE_MIN_JOUEURS = 3000     # croissance : seulement au-dessus de ce seuil
CROISSANCE_FACTEUR_24H = 2.0      # x2 en ~24h
CROISSANCE_FACTEUR_6H = 1.6       # x1.6 en ~6h
PALIERS = [2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000, 1000000]
MAX_NOTIFS_PAR_PASSAGE = 4
CLASSEMENTS = {"up-and-coming": "Jeux montants", "top-trending": "Tendances", "top-playing-now": "Les plus joués"}
TRADUIRE = True                   # traduit le principe du jeu en français
PAYS = ["all", "us", "br", "fr", "gb", "ph", "mx", "de", "id"]
ECHECS_AVANT_ALERTE = 3
HISTORIQUE_HEURES = 48
# ---------------------------------------------------------------------

NTFY_SERVER = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
DISCORD_BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN", "").strip()  # bot qui t'ecrit en prive
DISCORD_USER_ID = os.environ.get("DISCORD_USER_ID", "").strip()      # facultatif
DISCORD_WEBHOOK = os.environ.get("DISCORD_WEBHOOK", "").strip()      # autre option : un salon
DISCORD_API = "https://discord.com/api/v10"
DRY_RUN = os.environ.get("DRY_RUN") == "1"

ICI = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ICI, "data")
HIST_FILE = os.path.join(DATA, "historique.json")
ETAT_FILE = os.path.join(DATA, "alertes_envoyees.json")
PANNE_FILE = os.path.join(DATA, "panne.json")
COUV_FILE = os.path.join(DATA, "couverture.txt")
DM_FILE = os.path.join(DATA, "discord_dm.txt")
ALERT_CSV = os.path.join(ICI, "alertes.csv")
HEARTBEAT = os.path.join(ICI, "derniere_verification.txt")
UA = "Mozilla/5.0 (compatible; RobloxTrendWatcher/1.0)"

EMOJIS = re.compile("[\U00010000-\U0010FFFF⌀-⏿☀-➿️‍・•]")


def log(msg):
    print(f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} UTC  {msg}", flush=True)


def lire_json(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defaut


def ecrire_json(chemin, obj):
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


def get_json(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def format_nombre(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M".replace(".0M", "M")
    if n >= 1000:
        return f"{n / 1000:.1f}k".replace(".0k", "k")
    return str(int(n))


def lien_fortnite(nom):
    propre = re.sub(r"\[[^\]]*\]|\([^)]*\)", "", nom)
    propre = re.sub(r"[^\w ]", " ", propre)
    propre = re.sub(r"\s+", " ", propre).strip()
    return "https://fortnite.gg/creative?search=" + urllib.parse.quote(propre)


def principe(desc):
    """Principe du jeu tire de la description Roblox (partie 'How to play' si elle existe)."""
    if not desc:
        return ""
    propre = EMOJIS.sub("", desc)
    lignes = []
    for l in re.split(r"\r?\n", propre):
        l = re.sub(r"\s+", " ", re.sub(r"^[\s\-\*>:|]+", "", l)).strip()
        if len(l) >= 4:
            lignes.append(l)
    inutile = re.compile(
        r"code|discord|community|group|join|\blike (the|our|this|us)\b|\d+ ?likes|favorite|favourite|update|patch|"
        r"version|thumbs|follow|youtube|tiktok|twitter|credit|thank|tester|bug|report|copyright|https?://|^welcome|"
        r"\b(pc|mobile|console|xbox|tablet)\b", re.I)
    idx = next((i for i, l in enumerate(lignes) if re.match(r"(?i)how to play", l)), -1)
    if idx >= 0:
        choix = [l for l in lignes[idx + 1:] if not inutile.search(l) and not l.endswith(":")][:4]
    else:
        choix = [l for l in lignes if not inutile.search(l)][:2]
    txt = " / ".join(choix)
    return txt[:227].rstrip() + "..." if len(txt) > 230 else txt


GENRES_FR = {
    "action": "Action", "adventure": "Aventure", "entertainment": "Divertissement",
    "obby & platformer": "Obby & plateformes", "party & casual": "Party game", "puzzle": "Réflexion",
    "rpg": "RPG", "roleplay & avatar sim": "Jeu de rôle", "shooter": "Tir", "shopping": "Shopping",
    "simulation": "Simulation", "social": "Social", "sports & racing": "Sport & course",
    "strategy": "Stratégie", "survival": "Survie", "utility & other": "Autre",
    "escape": "Évasion", "animal sim": "Simulation d'animaux", "vehicle sim": "Simulation de véhicules",
    "sports": "Sport", "sandbox": "Bac à sable", "life": "Vie", "tycoon": "Tycoon",
    "incremental simulator": "Simulateur incrémental", "battlegrounds & fighting": "Combat",
    "horror": "Horreur", "story": "Histoire", "racing": "Course", "battle royale": "Battle royale",
    "tower defense": "Tower defense", "physics sim": "Simulation physique", "classic obby": "Obby classique",
    "tower obby": "Obby tour", "minigame": "Mini-jeux", "dress up": "Habillage", "hangout": "Discussion",
    "social deduction": "Déduction sociale", "job sim": "Simulation de métier", "open world action": "Action monde ouvert",
    "deathmatch shooter": "Tir (match à mort)", "action rpg": "RPG d'action", "turn-based rpg": "RPG au tour par tour",
    "coloring & drawing": "Coloriage & dessin", "music & audio": "Musique", "pet care": "Animaux de compagnie",
}
_cache_trad = {}


def traduire(texte):
    """Traduit en français (Google Traduction). En cas de souci, garde le texte d'origine."""
    if not texte or not TRADUIRE:
        return texte
    if texte in _cache_trad:
        return _cache_trad[texte]
    q = urllib.parse.quote(texte)
    services = [
        ("https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=auto&tl=fr&q=" + q,
         lambda r: r[0][0] if isinstance(r[0], list) else r[0]),
        ("https://api.mymemory.translated.net/get?langpair=en|fr&q=" + q,
         lambda r: r["responseData"]["translatedText"]),
    ]
    for url, extraire in services:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as rep:
                fr = extraire(json.loads(rep.read().decode("utf-8")))
            if fr and "MYMEMORY WARNING" not in fr:
                _cache_trad[texte] = fr
                return fr
        except Exception as e:  # noqa: BLE001
            log(f"Traduction impossible ({url.split('/')[2]}) : {e}")
    return texte


def genre_fr(g):
    if not g:
        return g
    return " / ".join(GENRES_FR.get(p.strip().lower()) or traduire(p.strip()) for p in g.split(" / "))


def message_discord(titre, message, lien="", lien_ff="", urgent=False):
    """Message Discord : un encadre rouge (urgent) ou orange, avec les liens en bas."""
    liens = []
    if lien:
        liens.append(f"[▶ Voir le jeu Roblox]({lien})")
    if lien_ff:
        liens.append(f"[🔎 Déjà sur Fortnite ?]({lien_ff})")
    desc = message + ("\n\n" + "  ·  ".join(liens) if liens else "")
    embed = {"title": titre[:256], "description": desc[:4000], "color": 0xE03131 if urgent else 0xF08C00,
             "timestamp": datetime.now(timezone.utc).isoformat()}
    if lien:
        embed["url"] = lien
    return {
        "content": "🚨 **URGENT**" if urgent else "🔥",
        "allowed_mentions": {"parse": []},
        "embeds": [embed],
    }


def requete_discord(url, corps=None, methode="POST", bot=False):
    """Appel a Discord (avec nouvel essai si Discord demande d'attendre)."""
    entetes = {"Content-Type": "application/json", "User-Agent": "DiscordBot (https://github.com, 1.0)"}
    if bot:
        entetes["Authorization"] = f"Bot {DISCORD_BOT_TOKEN}"
    donnees = json.dumps(corps).encode("utf-8") if corps is not None else None
    for essai in range(3):
        req = urllib.request.Request(url, data=donnees, headers=entetes, method=methode)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                txt = r.read().decode("utf-8")
            return json.loads(txt) if txt else None
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")
            if e.code == 429 and essai < 2:
                try:
                    attente = float(json.loads(detail).get("retry_after", 2))
                except ValueError:
                    attente = 2
                time.sleep(min(attente, 30) + 0.5)
                continue
            raise RuntimeError(f"HTTP {e.code} {detail[:200]}") from None
    return None


def salon_prive():
    """Conversation privee entre le bot et toi (retrouvee toute seule, puis gardee en memoire)."""
    try:
        with open(DM_FILE, encoding="utf-8") as f:
            canal = f.read().strip()
        if canal:
            return canal
    except OSError:
        pass
    uid = DISCORD_USER_ID
    if not uid:
        # Pas d'identifiant donne : on prend le proprietaire du serveur ou le bot a ete invite (toi)
        serveurs = requete_discord(DISCORD_API + "/users/@me/guilds", methode="GET", bot=True) or []
        if not serveurs:
            raise RuntimeError("le bot n'est sur aucun serveur : invite-le sur ton serveur Discord")
        uid = requete_discord(f"{DISCORD_API}/guilds/{serveurs[0]['id']}", methode="GET", bot=True)["owner_id"]
    canal = requete_discord(DISCORD_API + "/users/@me/channels", {"recipient_id": uid}, bot=True)["id"]
    os.makedirs(DATA, exist_ok=True)
    with open(DM_FILE, "w", encoding="utf-8") as f:
        f.write(canal)
    return canal


def envoyer_discord(payload):
    try:
        if DISCORD_BOT_TOKEN:
            requete_discord(f"{DISCORD_API}/channels/{salon_prive()}/messages", payload, bot=True)
        else:
            requete_discord(DISCORD_WEBHOOK, dict(payload, username="Alertes Roblox"))
        time.sleep(1)  # Discord limite le nombre de messages par seconde
    except Exception as e:  # noqa: BLE001  une notif ratee ne doit pas tout bloquer
        log(f"Discord impossible : {e}")


def notifier(titre, message, lien="", lien_ff="", urgent=False):
    if DRY_RUN or not (NTFY_TOPIC or DISCORD_WEBHOOK or DISCORD_BOT_TOKEN):
        log(f"[NOTIF{' URGENTE' if urgent else ''}] {titre} | {message}")
        return
    if DISCORD_BOT_TOKEN or DISCORD_WEBHOOK:
        envoyer_discord(message_discord(titre, message, lien, lien_ff, urgent))
    if not NTFY_TOPIC:
        return
    payload = {
        "topic": NTFY_TOPIC,
        "title": titre,
        "message": message,
        "priority": 5 if urgent else 4,
        "tags": ["rotating_light"] if urgent else ["fire"],
    }
    actions = []
    if lien:
        payload["click"] = lien
        actions.append({"action": "view", "label": "Voir le jeu Roblox", "url": lien})
    if lien_ff:
        actions.append({"action": "view", "label": "Déjà sur Fortnite ?", "url": lien_ff})
    if actions:
        payload["actions"] = actions
    req = urllib.request.Request(
        NTFY_SERVER + "/", data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": UA}, method="POST")
    try:
        urllib.request.urlopen(req, timeout=20).read()
    except Exception as e:  # une notif ratee ne doit pas tout bloquer
        log(f"Notification impossible : {e}")


def recuperer_jeux():
    jeux = {}
    derniere_erreur = ""
    sid = str(uuid.uuid4())
    for pays in PAYS:
        for sort_id, nom_c in CLASSEMENTS.items():
            url = ("https://apis.roblox.com/explore-api/v1/get-sort-content"
                   f"?sessionId={sid}&sortId={sort_id}&device=computer&country={pays}")
            try:
                for g in get_json(url).get("games", []):
                    gid = str(g.get("universeId") or "")
                    if not gid:
                        continue
                    j = jeux.setdefault(gid, {
                        "id": gid, "placeId": str(g.get("rootPlaceId", "")), "nom": g.get("name", "?"),
                        "joueurs": int(g.get("playerCount") or 0), "genre": g.get("genreL1") or "",
                        "classements": [], "pays": [], "cree": None, "description": ""})
                    code = "Monde" if pays == "all" else pays.upper()
                    if nom_c not in j["classements"]:
                        j["classements"].append(nom_c)
                    if code not in j["pays"]:
                        j["pays"].append(code)
            except Exception as e:
                derniere_erreur = f"{sort_id}/{pays} : {e}"
            time.sleep(0.3)

    ids = list(jeux)
    for i in range(0, len(ids), 50):
        paquet = ",".join(ids[i:i + 50])
        for essai in range(1, 4):
            try:
                d = get_json(f"https://games.roblox.com/v1/games?universeIds={paquet}")
                for x in d.get("data", []):
                    j = jeux.get(str(x.get("id")))
                    if not j:
                        continue
                    j["joueurs"] = int(x.get("playing") or j["joueurs"])
                    j["description"] = x.get("description") or ""
                    if x.get("created"):
                        j["cree"] = datetime.fromisoformat(x["created"].replace("Z", "+00:00"))
                    g1, g2 = x.get("genre_l1") or "", x.get("genre_l2") or ""
                    if g1:
                        j["genre"] = f"{g1} / {g2}" if g2 else g1
                break
            except Exception as e:
                if essai == 3:
                    log(f"Details indisponibles pour un paquet : {e}")
                else:
                    time.sleep(15 * essai)
        time.sleep(0.5)
    return jeux, derniere_erreur


def gerer_panne(nb_jeux, derniere_erreur):
    """Renvoie True si le passage doit s'arreter (panne)."""
    panne = lire_json(PANNE_FILE, None)
    if nb_jeux < 20:
        if not derniere_erreur:
            derniere_erreur = f"seulement {nb_jeux} jeux trouves (l'API Roblox a peut-etre change)"
        if not panne:
            panne = {"echecs": 0, "depuis": datetime.now(timezone.utc).isoformat(), "alerte": False}
        panne["echecs"] += 1
        panne["erreur"] = derniere_erreur
        log(f"ECHEC {panne['echecs']} de suite : {derniere_erreur}")
        if panne["echecs"] >= ECHECS_AVANT_ALERTE and not panne["alerte"]:
            depuis = datetime.fromisoformat(panne["depuis"]).strftime("%d/%m %H:%M UTC")
            notifier("La surveillance Roblox ne marche plus !",
                     f"{panne['echecs']} échecs de suite depuis {depuis}. Tu ne recevras plus d'alertes "
                     f"tant que ce n'est pas réparé. Erreur : {derniere_erreur}", urgent=True)
            panne["alerte"] = True
        ecrire_json(PANNE_FILE, panne)
        return True
    if panne:
        if panne.get("alerte"):
            notifier("La surveillance Roblox remarche", "Les alertes sont de nouveau actives.")
        os.remove(PANNE_FILE)
        log(f"Surveillance retablie apres {panne['echecs']} echec(s)")
    return False


def main():
    os.makedirs(DATA, exist_ok=True)
    if os.environ.get("TEST_NOTIF") == "1":
        notifier("Roblox Trend Watcher", "Message de test : les alertes arrivent bien en message privé sur Discord ! Tu recevras ici les jeux Roblox qui explosent.",
                 "https://www.roblox.com/charts")
        return

    jeux, derniere_erreur = recuperer_jeux()
    if gerer_panne(len(jeux), derniere_erreur):
        return

    now = datetime.now(timezone.utc)
    t_now = int(now.timestamp())
    hist = lire_json(HIST_FILE, None)
    premier_passage = hist is None
    hist = hist or {}
    deja_vus = set(hist)
    signature = ",".join(list(CLASSEMENTS) + PAYS)
    try:
        with open(COUV_FILE, encoding="utf-8") as f:
            nouvelle_couverture = f.read().strip() != signature
    except OSError:
        nouvelle_couverture = True

    for j in jeux.values():
        hist.setdefault(j["id"], []).append([t_now, j["joueurs"]])
    limite = t_now - HISTORIQUE_HEURES * 3600
    hist = {k: [p for p in v if p[0] > limite] for k, v in hist.items()}
    hist = {k: v for k, v in hist.items() if v}

    def joueurs_il_y_a(gid, h_min, h_max):
        pts = [p for p in hist.get(gid, []) if h_min <= (t_now - p[0]) / 3600 <= h_max]
        return min(pts, key=lambda p: p[0]) if pts else None

    etat = lire_json(ETAT_FILE, {})
    alertes = []
    for j in jeux.values():
        raisons, urgent = [], False
        age = (now - j["cree"]).total_seconds() / 86400 if j["cree"] else None
        age_txt = int(age) if age is not None else "?"
        if age is not None and age <= TRES_RECENT_MAX_JOURS and j["joueurs"] >= TRES_RECENT_MIN_JOUEURS:
            raisons.append(f"sorti de nulle part : jeu de {age_txt} jour(s)")
            urgent = True
        elif age is not None and age <= NOUVEAU_JEU_MAX_JOURS and j["joueurs"] >= NOUVEAU_JEU_MIN_JOUEURS:
            raisons.append(f"jeu sorti il y a {age_txt} jours")
        if (not premier_passage and not nouvelle_couverture and j["id"] not in deja_vus
                and j["joueurs"] >= APPARITION_MIN_JOUEURS
                and age is not None and age <= APPARITION_MAX_JOURS):
            raisons.append(f"débarque d'un coup dans {' / '.join(j['classements'])} ({', '.join(j['pays'])})")
            urgent = True
        croissance = False
        if j["joueurs"] >= CROISSANCE_MIN_JOUEURS:
            for (h1, h2, facteur, label) in ((18, 30, CROISSANCE_FACTEUR_24H, "24h"), (4, 8, CROISSANCE_FACTEUR_6H, "6h")):
                p = joueurs_il_y_a(j["id"], h1, h2)
                if p and p[1] > 0 and j["joueurs"] / p[1] >= facteur:
                    raisons.append(f"x{j['joueurs'] / p[1]:.1f} en {label}")
                    croissance = True
        if not raisons:
            continue

        palier = max([s for s in PALIERS if j["joueurs"] >= s], default=0)
        deja = etat.get(j["id"])
        if deja:
            nouveau_palier = palier > int(deja.get("palier", 0))
            relance = croissance and (t_now - int(deja.get("t", 0))) >= 24 * 3600
            if not nouveau_palier and not relance:
                continue
        alertes.append({
            **j, "age": age, "raisons": ", ".join(raisons), "urgent": urgent, "palier": palier,
            "lien": f"https://www.roblox.com/games/{j['placeId']}", "lien_ff": lien_fortnite(j["nom"]),
            "principe": traduire(principe(j["description"])), "genre": genre_fr(j["genre"]),
        })
    alertes.sort(key=lambda a: (not a["urgent"], -a["joueurs"]))

    if premier_passage:
        top = " | ".join(f"{a['nom']} ({format_nombre(a['joueurs'])})" for a in alertes[:3])
        notifier("Roblox Trend Watcher (cloud) lancé",
                 f"{len(jeux)} jeux suivis toutes les 15 min, même PC éteint." + (f" En feu en ce moment : {top}" if top else ""),
                 "https://www.roblox.com/charts")
    elif alertes:
        a_notifier = alertes if len(alertes) <= MAX_NOTIFS_PAR_PASSAGE else alertes[:MAX_NOTIFS_PAR_PASSAGE - 1]
        for a in a_notifier:
            msg = f"{format_nombre(a['joueurs'])} joueurs - {a['raisons']} - {a['genre']}."
            if a["principe"]:
                msg += f"\nPrincipe : {a['principe']}"
            msg += "\nDépêche-toi de le faire sur Fortnite !"
            titre = f"URGENT : {a['nom']} sort de nulle part !" if a["urgent"] else f"Fonce sur Fortnite : {a['nom']} explose"
            notifier(titre, msg, a["lien"], a["lien_ff"], urgent=a["urgent"])
        if len(alertes) > MAX_NOTIFS_PAR_PASSAGE:
            notifier("Roblox Trend Watcher", f"+ {len(alertes) - len(a_notifier)} autres jeux en forte hausse : voir alertes.csv sur GitHub",
                     "https://www.roblox.com/charts")

    nouveau_csv = not os.path.exists(ALERT_CSV)
    with open(ALERT_CSV, "a", encoding="utf-8-sig" if nouveau_csv else "utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        if nouveau_csv:
            w.writerow(["Date (UTC)", "Jeu", "Joueurs", "Raison", "Genre", "AgeJours", "Classements", "Lien", "Principe"])
        for a in alertes:
            etat[a["id"]] = {"t": t_now, "palier": a["palier"], "nom": a["nom"]}
            w.writerow([now.strftime("%Y-%m-%d %H:%M"), a["nom"], a["joueurs"],
                        ("URGENT - " if a["urgent"] else "") + a["raisons"], a["genre"],
                        "" if a["age"] is None else int(a["age"]),
                        f"{' / '.join(a['classements'])} [{', '.join(a['pays'])}]", a["lien"], a["principe"]])
    if nouveau_csv and not alertes:
        pass  # fichier cree avec juste l'en-tete

    ecrire_json(HIST_FILE, hist)
    ecrire_json(ETAT_FILE, etat)
    with open(COUV_FILE, "w", encoding="utf-8") as f:
        f.write(signature)
    # Une ligne par jour : garde le depot "actif" pour que GitHub ne coupe pas la surveillance
    with open(HEARTBEAT, "w", encoding="utf-8") as f:
        f.write(f"Derniere journee verifiee : {now:%Y-%m-%d}\n")
    log(f"Passage OK : {len(jeux)} jeux suivis, {len(alertes)} alerte(s)")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # on ne fait jamais echouer la tache : sinon GitHub t'envoie un e-mail a chaque fois
        log(f"ERREUR inattendue : {e!r}")
        sys.exit(0)
