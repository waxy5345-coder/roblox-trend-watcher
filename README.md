# Roblox Trend Watcher (cloud)

Surveille les classements Roblox (monde + 8 pays) toutes les 15 minutes sur les serveurs de GitHub,
**même quand ton PC est éteint**, et t'envoie un **message privé Discord** quand un jeu explose,
avec le principe du jeu en français.

- `roblox_watcher.py` : le script (les réglages sont en haut du fichier)
- `.github/workflows/roblox-watch.yml` : lance le script toutes les 15 minutes
- `alertes.csv` : historique de toutes les alertes (créé automatiquement)

## Mise en place du bot Discord

1. Va sur https://discord.com/developers/applications → **New Application** → nom « Alertes Roblox » → **Create**.
2. Menu **Bot** → **Reset Token** → **Copy**. Garde cette clé secrète (ne la partage avec personne).
3. Sur GitHub : **Settings → Secrets and variables → Actions → New repository secret**
   - Name : `DISCORD_BOT_TOKEN`
   - Secret : colle la clé → **Add secret**
4. Dans Discord, crée ton propre serveur (bouton **+** à gauche → **Créer le mien**) si tu n'en as pas.
5. Sur le site développeur, menu **OAuth2 → URL Generator** : coche **bot**, copie l'URL en bas,
   ouvre-la et ajoute le bot à **ton** serveur.
6. **Actions → Roblox Trend Watcher → Run workflow** → coche « Envoyer juste une notification de test ».
   Le bot doit t'écrire en privé.

Le bot t'écrit en privé à toi, le propriétaire du serveur où il a été invité.

## Bon à savoir
- GitHub lance parfois les tâches planifiées avec quelques minutes de retard (rarement plus).
- Si la surveillance échoue 3 fois de suite, tu reçois « La surveillance Roblox ne marche plus ! ».
- Pour arrêter : **Actions → Roblox Trend Watcher → ⋯ → Disable workflow**.
