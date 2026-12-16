## Nouveautés de la 0.1.39

- **Trouver la R36SX plus facilement.** Dans « Consoles diverses », il
  suffit maintenant de taper « R36SX ». L'app te demande ensuite quelle
  version tu as (v2.6 ou v2.7) et t'explique où lire le numéro sur ta
  console.
- La R36SX v2.7 mène directement à sa fiche, avec l'installation de
  TreeFrogUI. La v2.6 n'est pas encore prise en charge : l'app le dit,
  pour éviter d'installer des fichiers qui ne lui conviennent pas.
- Rappel de la 0.1.38 : installation de TreeFrogUI sur la carte SD de la
  R36SX v2.7, testée jusqu'au démarrage de la console.

## Windows

1. Télécharge **R36S-Studio-Setup.exe** (plus bas, dans « Assets ») et
   double-clique dessus.
2. Une fenêtre bleue « Windows a protégé votre ordinateur » (SmartScreen)
   peut s'afficher. C'est normal : R36S Studio n'a pas encore de certificat
   de signature, qui permettrait à Windows de reconnaître l'éditeur. Clique
   sur **Informations complémentaires**, puis sur **Exécuter quand même**.
3. Suis l'installation, puis lance R36S Studio depuis le raccourci du Bureau.

L'installeur met en place le dossier complet de l'application
(`R36S Studio.exe` et son dossier `_internal`) : ne copie jamais
`R36S Studio.exe` seul ailleurs, il ne démarrerait pas (« Failed to load
Python DLL »).

Pour mettre à jour : télécharge et lance le nouvel installeur, il remplace
l'ancienne version.

## Mac (macOS 12 ou plus récent)

1. Télécharge l'image qui correspond à ton Mac (plus bas, dans « Assets ») :
   - **R36S-Studio-macOS-AppleSilicon.dmg** pour un Mac avec puce Apple
     (M1, M2, M3, M4…) ;
   - **R36S-Studio-macOS-Intel.dmg** pour un Mac avec processeur Intel.

   Pour savoir : menu Pomme (en haut à gauche) → **À propos de ce Mac**, ligne « Puce » ou
   « Processeur ».
2. Double-clique sur le fichier `.dmg`, puis fais glisser **R36S Studio** sur
   le dossier **Applications**.
3. Premier lancement : double-clique sur R36S Studio dans Applications.
   macOS refuse de l'ouvrir (« Apple n'a pas pu vérifier… ») : R36S Studio
   n'est pas encore signé par un certificat Apple payant. Clique sur
   **Terminé**, puis ouvre **Réglages Système → Confidentialité et sécurité**,
   descends jusqu'à « Sécurité » et clique sur **Ouvrir quand même** (ton mot
   de passe est demandé), puis **Ouvrir**. Sur macOS 12 à 14, un **clic
   droit** sur l'app → **Ouvrir**, puis **Ouvrir** suffit. À faire une seule
   fois.
4. Pour lire et écrire ta carte SD, R36S Studio a besoin de l'**Accès complet
   au disque** : l'app te guide dès son ouverture (Réglages Système →
   Confidentialité et sécurité → Accès complet au disque → bouton **+** →
   R36S Studio).

**Mises à jour** : R36S Studio télécharge la nouvelle version tout seul et
ouvre sa fenêtre d'installation ; glisse l'app sur Applications et choisis
**Remplacer**. Refais ensuite l'étape 4 : retire l'ancienne ligne R36S Studio
de la liste (bouton **−**), puis rajoute l'app (bouton **+**). Décocher puis
recocher ne suffit pas.

<!--
Instructions Linux, à remettre quand Linux rejoindra la Release
(.github/workflows/release.yml, job publish).

## Linux

Décompresse le fichier, puis double-clique sur **R36S Studio** dans le dossier.
-->
