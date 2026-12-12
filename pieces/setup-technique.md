---
layout: default
title: Setup technique
nav_order: 5
permalink: /setup/
---

# Setup technique

Cette page documente l'architecture logicielle utilisée pour produire les enregistrements de ce site : comment un script Python pilote un orgue virtuel, quels mappings MIDI sont configurés, et comment reproduire l'ensemble.

## Architecture

Le flux complet ressemble à ceci :

```mermaid
flowchart TD
    A["Script Python<br/>(mido)"] -->|"MIDI<br/>(notes + CC jeux)"| B["loopMIDI Port<br/>(port virtuel Windows MIDI Services)"]
    B -->|"MIDI<br/>(entrée virtuelle)"| C["GrandOrgue<br/>+ orgue Saint-Jean-de-Luz"]
    C -->|audio| D["Sortie audio système<br/>(WASAPI)"]
    D -->|loopback| E["Script Python<br/>(soundcard + ffmpeg → MP3)"]
```

Chaque composant a un rôle précis :

- **Script Python** génère des événements MIDI (notes + changements de registration)
- **loopMIDI Port** est un port MIDI virtuel (bouclage de Windows MIDI Services) : ce qui entre d'un côté comme *Sortie* ressort de l'autre comme *Entrée*
- **GrandOrgue** reçoit ces événements, joue les sons via la banque d'échantillons
- Un second script Python **capture la sortie audio** du système via WASAPI loopback, et encode en MP3

## Logiciels installés

### GrandOrgue

Sampler open-source pour orgues virtuels, équivalent gratuit de Hauptwerk.

- **Version** : 3.17.3-1
- **Téléchargement** : [grandorgue.org](https://www.grandorgue.org/) ou [GitHub Releases](https://github.com/GrandOrgue/grandorgue/releases)
- **Emplacement local** : `D:/GrandOrgue/` : l'application (`bin/`, `lib/`, `share/`) et les données (`Organs/`, `Data/`, `Settings/`, `Cache/`…) dans le même dossier
- **Audio** : sortie par DirectSound. Le pilote ASIO Realtek est désactivé dans la configuration de GrandOrgue (`RtAudio.asio.Enabled=N`, `PortAudio.Enabled=N`), car il le faisait planter au démarrage

### Orgue Saint-Jean-de-Luz (Choeur)

Banque d'échantillons libre de Piotr Grabowski enregistrée sur l'orgue de chœur de la basilique Saint-Jean-Baptiste de Saint-Jean-de-Luz.

- **Source** : [piotrgrabowski.pl](https://piotrgrabowski.pl/) — version gratuite, téléchargement via panier (0€)
- **Format** : Hauptwerk (utilisable dans GrandOrgue avec l'ODF GrandOrgue fourni à part sur la [page des versions GrandOrgue](https://piotrgrabowski.pl/grandorgue-versions/))
- **Taille** : ~7 GB compressés, ~14 GB extraits
- **Emplacement local** : `D:/GrandOrgue/Organs/Saint-Jean-de-Luz (choeur).organ`
- **Réglages de chargement** : 16 bits + compression sans perte, soit environ 5,4 Go de mémoire au lieu de 13,9 Go en 24 bits

**Composition de l'instrument** :

| Division | Jeux disponibles |
|---|---|
| **Grand Orgue** | Bourdon 16, Flûte harmonique 8, Bourdon 8, Prestant 4, Quinte 2 2/3, Doublette 2, Tierce 1 3/5 |
| **Récit expressif** | Flûte 8, Flûte 4, Plein-jeu III, Trompette 8, Tremblant |
| **Pédale** | Soubasse 16, Flûte 8, Bourdon 8, Flûte 4, Flûte 2 |

L'instrument comporte également trois couplers (I/P, II/P, II/I) et dispose de trois canaux audio (front, rear, dry) pour la spatialisation.

### Port MIDI virtuel (Windows MIDI Services)

Windows 11 fournit désormais sa propre pile MIDI, **Windows MIDI Services**, qui sait créer des ports virtuels en bouclage. Elle remplace le logiciel loopMIDI utilisé au début du projet (et son piège : sous Windows 11 24H2, les ports loopMIDI restaient invisibles tant que le service `midisrv` n'avait pas été redémarré).

- **Composants** : *Windows MIDI Services Runtime and Tools* ([GitHub microsoft/MIDI](https://github.com/microsoft/MIDI/releases))
- **Port créé**, une fois pour toutes (il est enregistré dans la configuration MIDI et revient après chaque redémarrage) :

```powershell
midi.exe basic-loopback create --name "loopMIDI Port" --save-to-config
```

Le nom `loopMIDI Port` a été gardé pour que la configuration de GrandOrgue reste valable. Côté Python, mido le voit avec un **numéro qui varie** (`loopMIDI Port 1`, `loopMIDI Port 2`…) selon l'ordre d'énumération des ports : les scripts le cherchent donc par son préfixe (`scripts/environnement.py`).

### Python et uv

Les scripts tournent sous Python 3.12, géré par [uv](https://docs.astral.sh/uv/). Les dépendances (mido, python-rtmidi, soundcard, soundfile, numpy, bibliothèques Google…) sont déclarées dans `pyproject.toml` ; uv crée l'environnement au premier lancement :

```bash
uv run scripts/play_midi.py assets/midi/exemple4.mid --stops fonde
```

## Configuration MIDI de GrandOrgue

Une fois l'orgue chargé dans GrandOrgue, il faut **apprendre** à chaque clavier et à chaque jeu un événement MIDI spécifique (fonction "MIDI Learn"). Voici les mappings configurés pour ce projet.

Vue d'ensemble du routing MIDI :

```mermaid
flowchart LR
    S["Script Python"]
    S -->|"canal 1<br/>Note On/Off"| PED["Clavier Pédale"]
    S -->|"canal 2<br/>Note On/Off"| GO["Clavier Grand Orgue"]
    S -->|"canal 16<br/>Control Change 127"| JX["Jeux (tirants)"]
    JX -->|"CC 20-26"| JGO["7 jeux Grand Orgue<br/>Bourdon 16, Flûte h. 8, Bourdon 8,<br/>Prestant 4, Quinte 2 2/3, Doublette 2, Tierce"]
    JX -->|"CC 27-30"| JREC["4 jeux Récit<br/>Flûte 8, Flûte 4,<br/>Plein-jeu III, Trompette 8"]
    JX -->|"CC 31"| TREM["Tremblant (global)"]
    JX -->|"CC 40-44"| JPED["5 jeux Pédale<br/>Soubasse 16, Flûte 8,<br/>Bourdon 8, Flûte 4, Flûte 2"]
```

### Claviers (Note On / Note Off)

| Division | Canal MIDI | Index mido (channel=) |
|---|---|---|
| Grand Orgue | 2 | 1 |
| Pédale | 1 | 0 |
| Récit expressif | 3 (à apprendre, voir [Assistant d'harmonie](#assistant-dharmonie)) | 2 |

Le Récit n'est pas mappé au niveau clavier car les exemples pédagogiques n'en ont pas besoin, mais ses **jeux** le sont et peuvent servir à colorer la sonorité via les couplers.

### Jeux (Control Change sur canal MIDI 16 = index 15)

Tous les tirants ont été MIDI-learned en envoyant un **Control Change** de valeur **127** sur le **canal 16**. En conséquence, chaque envoi d'un CC identifié (toujours avec valeur 127) **bascule** l'état du jeu entre ON et OFF.

| CC | Jeu | Division |
|---|---|---|
| 20 | Bourdon 16 | Grand Orgue |
| 21 | Flûte harmonique 8 | Grand Orgue |
| 22 | Bourdon 8 | Grand Orgue |
| 23 | Prestant 4 | Grand Orgue |
| 24 | Quinte 2 2/3 | Grand Orgue |
| 25 | Doublette 2 | Grand Orgue |
| 26 | Tierce 1 3/5 | Grand Orgue |
| 27 | Flûte 8 | Récit |
| 28 | Flûte 4 | Récit |
| 29 | Plein-jeu III | Récit |
| 30 | Trompette 8 | Récit |
| 31 | Tremblant | (global) |
| 40 | Soubasse 16 | Pédale |
| 41 | Flûte 8 | Pédale |
| 42 | Bourdon 8 | Pédale |
| 43 | Flûte 4 | Pédale |
| 44 | Flûte 2 | Pédale |

Les numéros CC 32 à 39 sont sautés pour éviter les collisions avec des CC standards MIDI (Bank Select LSB notamment).

### Sauvegarde de la configuration

GrandOrgue sauvegarde automatiquement les MIDI-learn dans un fichier `.cmb` au chemin :

```
D:/GrandOrgue/Data/<hash-de-l-orgue>.cmb
```

Un backup manuel est recommandé : copier ce fichier ailleurs pour pouvoir restaurer rapidement en cas de besoin.

## Scripts Python

Les scripts sont dans le dossier [`/scripts`](https://github.com/ffdumont/chorals-orgue/tree/main/scripts) du repo :

### `stops_control_sjdl.py` (et `stops_control_begard.py`)

Module réutilisable qui définit la table `CC_STOPS` (mapping nom → numéro de CC) et la classe `Stops` pour basculer les jeux. Expose aussi des presets (`doux`, `fonde`, `plein_jeu`).

### `play_midi.py`

Joueur simple d'un fichier MIDI. Optionnellement tire une registration prédéfinie avant la lecture :

```bash
uv run scripts/play_midi.py chorale.mid --stops doux
```

### `humanize.py`

Applique un jitter d'attaque et une articulation légère à un fichier MIDI pour éviter l'effet mécanique :

```bash
uv run scripts/humanize.py source.mid sortie.mid --jitter 10 --articulation 0.08
```

### `demo_registration.py`

Improvisation en 5 phases qui illustre le pilotage dynamique des jeux pendant la musique.

### `record_all.py`

Pipeline complet qui enregistre tous les exemples du site en MP3. Pour chaque pièce :

1. Tire les jeux via MIDI CC
2. Démarre la capture audio WASAPI loopback (via `soundcard`)
3. Envoie le MIDI à GrandOrgue
4. Arrête la capture, sauve en WAV
5. Convertit en MP3 via ffmpeg (qualité VBR ~190 kbps)
6. Passe à la pièce suivante

Le résultat : 5 fichiers MP3 dans `assets/audio/` produits sans aucune intervention manuelle.

## Assistant d'harmonie

`scripts/harmonie.py` se place entre un clavier MIDI (Komplete Kontrol 61) et GrandOrgue pour étudier les accords **avec un seul clavier et sans pédalier** : la main droite joue au Grand Orgue, la main gauche au Récit, et la Pédale suit automatiquement la fondamentale de l'accord tenu à gauche. La console affiche l'accord reconnu, son renversement et son degré dans la tonalité.

```mermaid
flowchart LR
    KK["Komplete Kontrol 61<br/>(entrée MIDI)"] --> S["scripts/harmonie.py"]
    S -->|"canal 2 : main droite"| GO["Grand Orgue"]
    S -->|"canal 3 : main gauche"| REC["Récit"]
    S -->|"canal 1 : basse auto"| PED["Pédale"]
    S -->|"canal 16 : CC 61"| BX["Boîte du Récit"]
    S --> T["Console : accord,<br/>renversement, degré"]
```

| Commande | Effet |
|---|---|
| `uv run scripts/harmonie.py --list` | liste les ports MIDI (`*` = port retenu) |
| `uv run scripts/harmonie.py --tonalite do` | jeu normal, degrés en do majeur (`sol`, `sib`, `fa#`, `re-mineur`…) |
| `--basse reelle` | la Pédale joue la note la plus grave plutôt que la fondamentale (pour entendre les renversements) |
| `--sans-pedale` | pas de basse automatique |
| `--gauche-go` | repli : main gauche au Grand Orgue tant que le Récit n'est pas mappé |
| `--split 55` | déplace le point de partage (note MIDI, défaut 60 = do central) |
| `--stops fonde` | autre registration de départ (défaut : Flûte harm. 8 au GO, Flûte 8 au Récit, Soubasse 16) |
| `--cc-expression 11` | CC de la pédale d'expression du clavier, routé vers la boîte du Récit (CC 61) |
| `--intervalles` | affiche aussi les notes seules et les intervalles |
| `--selftest` | vérifie l'analyse d'accords sans matériel |
| `--midi FICHIER.mid` | **sans clavier** : joue le fichier à travers l'assistant, vers GrandOrgue (main gauche = notes sous le partage, canal indifférent) |
| `--rendre ENTREE.mid SORTIE.mid` | **sans matériel** : écrit ce que l'assistant produit (pistes Grand Orgue / Récit / Pédale) et liste les accords |

Les tutoriels (ex. [enchaînements en do]({{ '/pieces/harmonie/' | relative_url }})) sont fabriqués par `uv run scripts/build_harmonie.py` à partir d'une suite d'accords écrite dans le script. Il produit le fichier « joué au clavier » (`assets/midi/<clé>_clavier.mid`), son rendu à trois portées (`assets/midi/<clé>.mid`) et la partition MusicXML avec les degrés sous la pédale. La capture vidéo joue ensuite le fichier clavier à travers l'assistant : `uv run scripts/record_all_videos.py harmonie_do`.

Règles de la basse automatique : un nouvel accord reconnu relâche l'ancienne basse puis joue la nouvelle ; un intervalle ou un accord non reconnu garde la basse en cours (on peut poser l'accord note par note) ; plus aucune note à gauche relâche la basse. Dans les cas ambigus (la-do-mi-sol), la lecture dont la fondamentale est à la basse est privilégiée. En mineur, le VII naturel et le vii° harmonique sont tous deux reconnus.

### Configuration GrandOrgue (une fois)

1. **Pendant l'assistant, GrandOrgue ne doit écouter que `loopMIDI Port`.** Le clavier Grand Orgue a aussi un évènement MIDI qui vient directement de `KOMPLETE KONTROL - 1` (canal 1), pour jouer au clavier sans script. Ne pas le supprimer : désactiver plutôt l'entrée `KOMPLETE KONTROL` dans les périphériques MIDI de GrandOrgue (Audio/MIDI > MIDI devices) pendant qu'on utilise `harmonie.py`, et la réactiver ensuite pour le jeu direct. Sinon, chaque note de la main droite sonne deux fois, la main gauche sonne aussi au GO, et GrandOrgue peut garder le port du clavier occupé.
2. **MIDI-learn du Récit sur le canal 3** : lancer `uv run scripts/harmonie.py --learn-recit` (un do toutes les 1,5 s sur le canal 3), puis dans GrandOrgue clic droit sur le clavier du Récit → MIDI → « Attendre évènement MIDI ». Arrêter le script (Ctrl+C), valider, `File > Save`, et recopier le `.cmb` dans `D:/GrandOrgue/Settings/backup-midi-mapping-sjdl.cmb`.
3. **Logiciel Komplete Kontrol fermé** (conflit ASIO) : le clavier sert de simple contrôleur MIDI.

Le tout premier accord après l'ouverture de GrandOrgue peut tomber dans le vide (cold start audio) : sans conséquence en jeu live.

## Génération des partitions PNG

Les partitions affichées dans les pages de pièces sont générées depuis les fichiers MIDI via MuseScore 4 en ligne de commande :

```bash
"C:/Program Files/MuseScore 4/bin/MuseScore4.exe" fichier.mid -o fichier.png -T 10
```

L'option **`-T 10`** recadre automatiquement le PNG au contenu musical avec une marge de 10 pixels. Sans elle, MuseScore exporte la page A4 entière (la musique n'occupe qu'un quart en haut, tout le reste est blanc), ce qui produit un gros vide sous la partition dans le wiki.

MuseScore génère un fichier par page en suffixant `-1`, `-2`, etc. au nom de sortie — pour les exemples courts de ce site, seule la page 1 existe (`exemple1-1.png`).

## Reproductibilité

Pour répliquer ce setup sur une machine Windows :

1. **Installer les logiciels** :
   - GrandOrgue (lien ci-dessus)
   - Windows MIDI Services, puis créer le port `loopMIDI Port` (commande ci-dessus)
   - uv (`winget install astral-sh.uv`) : il installe lui-même Python 3.12 et les dépendances
   - ffmpeg (`winget install Gyan.FFmpeg.Essentials`, pour l'encodage, optionnel si on ne fait que jouer)
   - MuseScore 4 (`winget install Musescore.Musescore`, pour les partitions, optionnel)

2. **Télécharger et extraire** la banque Saint-Jean-de-Luz Choeur depuis piotrgrabowski.pl (le fichier audio de 7 GB + l'ODF GrandOrgue).

3. **Charger l'orgue** dans GrandOrgue (File > Load organ), choisir 16 bit / 2 canaux pour économiser la RAM.

4. **Configurer les MIDI-learn** :
   - Clic droit sur chaque clavier virtuel → MIDI → "Attendre évènement MIDI" → envoyer une note sur le canal voulu
   - Clic droit sur chaque tirant de jeu → MIDI → idem avec le CC voulu

5. **Sauvegarder** (File > Save) pour que les mappings soient persistés dans le `.cmb`.

6. **Cloner le repo** et exécuter les scripts :
   ```bash
   git clone https://github.com/ffdumont/chorals-orgue.git
   cd chorals-orgue
   uv run scripts/play_midi.py assets/midi/exemple4.mid --stops fonde
   ```
