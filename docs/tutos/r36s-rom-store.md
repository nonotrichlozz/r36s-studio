# R36S ROM STORE : installer des jeux, BIOS et thèmes directement depuis ta R36S

*Tuto R36S Studio par Aretro — basé sur la version 0.7.3-beta (29 novembre 2026)*

## À quoi ça sert ?

Normalement, pour ajouter quelque chose sur ta R36S, tu sors la carte SD, tu la branches sur un PC et tu copies les fichiers au bon endroit.

**R36S ROM STORE** fait ça à ta place, directement sur la console, en Wi-Fi. C'est une appli gratuite qui s'ouvre dans la section **Ports**. Dedans, tu trouves :

- **ROMs** : un catalogue de jeux par système, avec recherche, favoris et jaquettes. Tu choisis la carte de destination (**SD1** ou **SD2**) et l'appli télécharge et range le jeu au bon endroit.
- **BIOS du système** : vérifie quels BIOS manquent, puis les télécharge et les installe.
- **Bibliothèque de jeux** : la liste des jeux déjà présents sur ta console, que tu peux lancer depuis l'appli.
- **Temas Store** : des thèmes pour l'interface de la console.
- **Utilitaires et outils** : analyse et test de la carte SD (dont la détection des fausses capacités), testeur des sticks et boutons, gestion du Wi-Fi, serveur FTP, gestionnaire de fichiers, PortMaster, informations batterie, date et heure, sauvegarde des réglages…

> ⚠️ **Important**
> - C'est une version **BETA**, faite par la communauté (projet brésilien de JammesPark, dérivé du R36S PORT HUB de Lag do Lira). Ce n'est pas une boutique officielle.
> - L'appli n'existe qu'en portugais, anglais, espagnol et russe. Passe-la en **anglais** dans les réglages si besoin.
> - Ne télécharge que des jeux et des BIOS que tu as le droit d'avoir.
> - **Sauvegarde ta carte SD avant** (R36S Studio le fait avec « Sauvegarder ma carte »).

## Compatibilité

| Console / système | État d'après le projet |
|---|---|
| R36S et R36H | Testées sur la vraie console |
| dArkOSen | Testé, quelques différences dans les boutons |
| Arch R | Installation testée, le reste dépend de la version |
| dArkOSRE, dArkOS, ArkOS | Systèmes visés, tests en cours |
| Clones et autres écrans | Pas encore validés |

Il faut que le moteur **LÖVE 11.5** soit présent sur la console (c'est le cas sur les systèmes listés au-dessus).

## Méthode 1 : l'installateur automatique (le plus simple)

1. Télécharge le fichier **`INSTALAR_R36S_ROM_STORE.sh`** :
   https://raw.githubusercontent.com/JammesPark/R36S-ROM-STORE/main/INSTALAR_R36S_ROM_STORE.sh
2. Copie-le dans le dossier **`ports`** de ta carte SD.
3. Remets la carte dans la console et **connecte-la au Wi-Fi**.
4. Dans EmulationStation, va dans **Ports** et lance **INSTALAR_R36S_ROM_STORE**.
5. Le script télécharge la dernière version complète, vérifie le fichier et installe l'appli.

## Méthode 2 : le ZIP complet (sans connexion pendant l'installation)

1. Télécharge **`R36S_ROM_STORE_0.7.3-beta.zip`** :
   https://github.com/JammesPark/R36S-ROM-STORE/releases/download/store-v0.7.3-beta/R36S_ROM_STORE_0.7.3-beta.zip
2. Décompresse-le dans le dossier **`ports`** de ta carte SD. Tu dois obtenir :

   ```text
   ports/
   ├── R36S ROM STORE.sh
   └── r36sromstore/
   ```

3. Remets la carte dans la console. Si l'appli n'apparaît pas, redémarre EmulationStation.
4. Ouvre **R36S ROM STORE** dans **Ports**.
5. Connecte la console à Internet pour la première synchronisation du catalogue.

## Premier lancement

1. Connecte-toi au Wi-Fi (menu **Utilitaires et outils** › gestion du Wi-Fi si besoin).
2. Va dans **Configurations** › **Préférences** pour mettre la langue en **English**.
3. Ouvre **ROMs**, choisis un système puis un jeu.
4. Choisis la carte de destination (**SD1** ou **SD2**) et lance le téléchargement.
5. Suis la progression dans la **Centrale de téléchargements** (bouton **START**).
6. Une fois terminé, le jeu apparaît dans EmulationStation (redémarre-le si besoin).

## Les boutons

| Bouton | Action |
|---|---|
| Croix / stick gauche | Se déplacer |
| **A** | Ouvrir, valider |
| **B** | Retour, annuler |
| **X** | Rechercher dans la liste des ROMs |
| **Y** | Rafraîchir la liste des ROMs ; actions dans la Centrale de téléchargements |
| **L1 / R1** | Changer d'onglet ou de page |
| **L2 / R2** | Changer l'affichage (liste, grille, vitrine) |
| **SELECT** | Ajouter ou retirer des favoris |
| **START** | Ouvrir la Centrale de téléchargements |

Selon le système, les boutons peuvent être inversés. L'outil **Test des contrôles** permet de vérifier.

## Problèmes courants

- **L'appli ne s'ouvre pas ou écran bleu** : vérifie que le ZIP est décompressé en entier, que `R36S ROM STORE.sh` et `r36sromstore/` sont bien côte à côte dans `ports`, puis redémarre EmulationStation. Les journaux sont dans `ports/r36sromstore/logs/`.
- **Catalogue vide (« 0 ROMs »)** : vérifie le Wi-Fi, la date et l'heure de la console, et l'espace libre.
- **Téléchargement bloqué** : ouvre la Centrale de téléchargements (START), puis **Y** pour les actions, et relance. La version 0.7.3 corrige les téléchargements bloqués à la fin.
- **Pas de jaquette** : certaines ROMs n'en ont pas, attends que la page se charge.
- **Mise à jour depuis une ancienne version (0.7.0 ou moins)** : réinstalle avec le script ou le ZIP complet, car le dossier s'appelle maintenant `r36sromstore/`. Garde ta sauvegarde tant que tout n'est pas vérifié.

## Liens

- Projet R36S ROM STORE (GitHub) : https://github.com/JammesPark/R36S-ROM-STORE
- Toutes les versions : https://github.com/JammesPark/R36S-ROM-STORE/releases
- Signaler un problème : https://github.com/JammesPark/R36S-ROM-STORE/issues
- R36S Studio (pour sauvegarder et préparer ta carte) : https://github.com/nonotrichlozz/r36s-studio
