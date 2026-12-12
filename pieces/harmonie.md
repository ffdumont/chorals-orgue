---
layout: default
title: Assistant d'harmonie — enchaînements en do
nav_order: 5
permalink: /pieces/harmonie/
---

{% include sync_head.html %}

# Assistant d'harmonie — 1. Enchaînements en do majeur

L'assistant d'harmonie permet d'étudier les accords à l'orgue **avec un seul clavier et sans pédalier**. On joue la mélodie de la main droite et les accords de la main gauche ; l'assistant envoie chaque main sur un clavier différent de l'orgue, **ajoute tout seul la basse à la pédale** et nomme l'accord joué.

Ce premier tutoriel parcourt les enchaînements de base en do majeur : cadence parfaite, accords de sixte et de septième de dominante, marche de quintes.

## Écouter et suivre

{% include sync_video.html video_id="rnaj_O-AxG8" midi_key="harmonie_do" title="Assistant d'harmonie : enchaînements en do majeur" %}

Sous la pédale, la partition indique pour chaque accord son **degré** (I, IV, V7…) et son **nom** (Do, Fa, Sol7…), tels que l'assistant les reconnaît.

## Ce qu'on joue, ce qu'on entend

| | On joue | L'assistant l'envoie | Jeu |
|---|---|---|---|
| **Main droite** | la mélodie, au-dessus du do central | au **Grand Orgue** | Flûte harmonique 8' |
| **Main gauche** | l'accord, sous le do central | au **Récit** | Flûte 8' |
| **Pédale** | rien | la **fondamentale** de l'accord de la main gauche | Soubasse 16' |

La main gauche joue chaque accord dans la position la plus proche du précédent : elle se déplace très peu et garde les notes communes. L'accord est donc souvent renversé (la basse de la main gauche n'est pas la fondamentale). L'assistant retrouve quand même la fondamentale et la donne à la pédale : on **entend une harmonie à l'état fondamental**, bien assise, sans avoir à chercher la basse.

## L'enchaînement, accord par accord

| Mesure | Degré | Accord | Main gauche | Lu par l'assistant | Pédale |
|---|---|---|---|---|---|
| 1 | I | Do | do – mi – sol | état fondamental | do |
| | IV | Fa | do – fa – la | 2e renversement | fa |
| 2 | V | Sol | si – ré – sol | 1er renversement | sol |
| | I | Do | do – mi – sol | état fondamental | do |
| 3 | vi | La m | do – mi – la | 1er renversement | la |
| | ii | Ré m | ré – fa – la | état fondamental | ré |
| 4 | V7 | Sol7 | si – ré – fa – sol | 1er renversement | sol |
| | I | Do | do – mi – sol | état fondamental | do |
| 5 | IV | Fa | do – fa – la | 2e renversement | fa |
| | V | Sol | si – ré – sol | 1er renversement | sol |
| 6 | iii | Mi m | si – mi – sol | 2e renversement | mi |
| | vi | La m | do – mi – la | 1er renversement | la |
| 7 | ii | Ré m | ré – fa – la | état fondamental | ré |
| | V7 | Sol7 | si – ré – fa – sol | 1er renversement | sol |
| 8 | I | Do | do – mi – sol | état fondamental | do |

Les chiffres romains suivent l'usage courant : **majuscule** pour un accord majeur (I, IV, V), **minuscule** pour un accord mineur (ii, iii, vi).

## Ce qu'il faut écouter

- **La cadence parfaite V → I** (mesures 2, 4 et 7-8) : c'est la ponctuation la plus forte de la musique tonale. Avec la septième (V7), elle est encore plus nette : le **si** monte au **do**, le **fa** descend au **mi**. Suivez ces deux notes dans la portée du Récit.
- **La marche de quintes vi → ii → V → I** (mesures 3-4, puis 6-8) : la basse descend de quinte en quinte (la, ré, sol, do). Écoutez la pédale : chaque accord semble appeler le suivant.
- **Les accords mineurs** (ii, iii, vi) colorent la phrase sans la faire sortir du ton : ce sont les « parents » des accords majeurs (vi est le relatif de I).
- **Les notes communes** : de I à IV, le do reste ; de ii à V7, le ré et le fa restent. À l'orgue, on les **tient** sans les répéter : c'est ce qui donne le legato. La partition les montre rejouées à chaque accord, pour rester lisible.

## Essayer soi-même

Avec le clavier branché, l'assistant reconnaît en direct ce que l'on joue :

```bash
uv run scripts/harmonie.py --tonalite do
```

Sans clavier, on peut lui faire jouer un fichier MIDI préparé « comme au clavier » (une seule portée, la main gauche sous le do central). C'est ainsi que la vidéo ci-dessus a été réalisée :

```bash
uv run scripts/harmonie.py --midi assets/midi/harmonie_do_clavier.mid --tonalite do
```

La mise en route (ports MIDI, clavier du Récit, options) est décrite dans le [setup technique]({{ '/pieces/setup-technique/' | relative_url }}#assistant-dharmonie).

Orgue utilisé : **Saint-Jean-de-Luz (Chœur)**, échantillons de Piotr Grabowski, joués dans GrandOrgue.

## Ressources

- [Ce qu'on joue au clavier (MIDI)](/chorals-orgue/assets/midi/harmonie_do_clavier.mid)
- [Ce que l'assistant en fait : Grand Orgue, Récit, Pédale (MIDI)](/chorals-orgue/assets/midi/harmonie_do.mid)
- [Partition (MusicXML)](/chorals-orgue/assets/scores/harmonie_do.musicxml)
