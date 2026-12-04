# Roblox Trend Watcher (cloud)

Surveille les classements Roblox (monde + 8 pays) toutes les 15 minutes sur les serveurs de GitHub,
**même quand ton PC est éteint**, et envoie une notification sur ton téléphone (appli **ntfy**)
quand un jeu explose, avec le principe du jeu.

- `roblox_watcher.py` : le script (les réglages sont en haut du fichier)
- `.github/workflows/roblox-watch.yml` : lance le script toutes les 15 minutes
- `alertes.csv` : historique de toutes les alertes (créé automatiquement)

## Mise en place

### 1. Téléphone
1. Installe l'appli **ntfy** (Google Play ou App Store).
2. Appuie sur **+**, colle le nom de ton canal secret (fichier `CANAL-SECRET-ntfy.txt`, **pas** dans ce dépôt),
   laisse le serveur `ntfy.sh`, valide.
3. Android : dans les réglages du canal, autorise les notifications prioritaires pour que les alertes URGENT sonnent fort.

### 2. GitHub
1. Crée un compte sur github.com si tu n'en as pas.
2. **New repository** → nom `roblox-trend-watcher` → **Public** (minutes gratuites illimitées ;
   ton canal reste caché dans un secret) → **Create repository**.
3. **uploading an existing file** → glisse **tout le contenu** du dossier `RobloxTrendWatcher-Cloud`
   (y compris le dossier `.github`) → **Commit changes**.
4. **Settings → Secrets and variables → Actions → New repository secret**
   - Name : `NTFY_TOPIC`
   - Secret : ton canal secret → **Add secret**
5. **Actions** → si GitHub le demande, active les workflows → **Roblox Trend Watcher** → **Run workflow**
   → coche « Envoyer juste une notification de test » → **Run workflow**. Tu dois recevoir la notif sur ton téléphone.
6. Relance **Run workflow** sans cocher la case : tu reçois « Roblox Trend Watcher (cloud) lancé ».
   Ensuite ça tourne tout seul toutes les 15 minutes.

## Bon à savoir
- GitHub lance parfois les tâches planifiées avec quelques minutes de retard (rarement plus).
- Si la surveillance échoue 3 fois de suite, tu reçois « La surveillance Roblox ne marche plus ! ».
- Pour arrêter : **Actions → Roblox Trend Watcher → ⋯ → Disable workflow**.
- Dépôt privé au lieu de public : GitHub ne donne que 2 000 minutes gratuites par mois ;
  passe alors le `cron` à `'*/30 * * * *'` dans le workflow.
