"""
Tutoriel de l'assistant d'harmonie : fabrique, sans materiel, tout ce dont la
page a besoin, a partir d'une suite d'accords ecrite ci-dessous.

  1. assets/midi/<cle>_clavier.mid : ce que l'on joue sur UN clavier
     (main droite = melodie, main gauche = accords sous le do central).
  2. assets/midi/<cle>.mid : ce que l'assistant en fait (harmonie.rendre) :
     Grand Orgue / Recit / Pedale automatique.
  3. assets/scores/<cle>.musicxml + .timemap.json (build_scores), puis les
     degres (I, IV, V7...) et le nom des accords ajoutes en paroles sous la
     portee de pedale.

La capture video joue ensuite le fichier clavier a travers l'assistant, en
direct vers GrandOrgue (record_all_videos.py <cle>).

Usage :
    uv run scripts/build_harmonie.py            # tous les exercices
    uv run scripts/build_harmonie.py harmonie_do
"""
import itertools
import re
import sys
import xml.etree.ElementTree as ET

import mido

from build_scores import build_one
from environnement import MIDI_DIR, SCORES_DIR
from harmonie import (BasseAuto, analyser, chiffrage_court, lire_tonalite,
                      rendre)

TPB = 480
BLANCHE, RONDE = 2 * TPB, 4 * TPB

# (degre attendu, main gauche, melodie, duree)
EXERCICES = {
    'harmonie_do': dict(
        tonalite='do', tempo=60,
        accords=[
            ('I',  (48, 52, 55),     76, BLANCHE), ('IV', (48, 53, 57),     77, BLANCHE),
            ('V',  (47, 50, 55),     74, BLANCHE), ('I',  (48, 52, 55),     72, BLANCHE),
            ('vi', (48, 52, 57),     76, BLANCHE), ('ii', (50, 53, 57),     77, BLANCHE),
            ('V7', (47, 50, 53, 55), 74, BLANCHE), ('I',  (48, 52, 55),     72, BLANCHE),
            ('IV', (48, 53, 57),     69, BLANCHE), ('V',  (47, 50, 55),     71, BLANCHE),
            ('iii', (47, 52, 55),    67, BLANCHE), ('vi', (48, 52, 57),     72, BLANCHE),
            ('ii', (50, 53, 57),     69, BLANCHE), ('V7', (47, 50, 53, 55), 71, BLANCHE),
            ('I',  (48, 52, 55),     72, RONDE),
        ]),
}


def _pedales(sequence, gauche, tonalite):
    """Notes de pedale jouees en appliquant `sequence` [(appui, note)] a la
    main gauche `gauche`, avec la basse automatique."""
    basse, g = BasseAuto(), set(gauche)
    basse.note = basse.cible(g, analyser(g, tonalite)) if g else None
    jouees = []
    for appui, n in sequence:
        (g.add if appui else g.discard)(n)
        jouees += [p for t, p in basse.maj(g, analyser(g, tonalite)) if t == 'note_on']
    return jouees


def _ordre_sans_eclair(avant, apres, tonalite):
    """Ordre des relachements puis des appuis de la main gauche qui ne fait
    passer la pedale par aucune note intermediaire : en direct, les notes d'un
    meme instant arrivent l'une apres l'autre, et un etat transitoire reconnu
    comme accord (ex. si-re-fa) ferait claquer une note de pedale parasite."""
    lever = sorted(set(avant) - set(apres))
    poser = sorted(set(apres) - set(avant))
    meilleur = None
    for l in itertools.permutations(lever):
        for p in itertools.permutations(poser):
            seq = [(False, n) for n in l] + [(True, n) for n in p]
            n = len(_pedales(seq, avant, tonalite))
            if meilleur is None or n < meilleur[0]:
                meilleur = (n, seq)
            if n <= 1:
                return seq
    return meilleur[1]


def composer(cle, ex):
    """Ecrit <cle>_clavier.mid et renvoie son chemin."""
    tonalite = lire_tonalite(ex['tonalite'])
    f = mido.MidiFile(ticks_per_beat=TPB)
    p = mido.MidiTrack()
    f.tracks.append(p)
    p.append(mido.MetaMessage('track_name', name='Clavier', time=0))
    p.append(mido.MetaMessage('set_tempo', tempo=mido.bpm2tempo(ex['tempo']), time=0))
    p.append(mido.MetaMessage('time_signature', numerator=4, denominator=4, time=0))
    p.append(mido.MetaMessage('key_signature', key='C', time=0))

    evts = []           # (tick, ordre, msg) : ordre garde la sequence choisie
    t, gauche, melodie = 0, (), None
    for degre, lh, mel, duree in ex['accords']:
        a = analyser(lh, tonalite)
        if a.degre != degre:
            raise ValueError(f'{cle} : {lh} lu {a.degre}, attendu {degre}')
        seq = []
        if melodie is not None and melodie != mel:
            seq.append((False, melodie))
        seq += _ordre_sans_eclair(gauche, lh, tonalite)
        if melodie != mel:
            seq.append((True, mel))
        for i, (appui, n) in enumerate(seq):
            evts.append((t, i, mido.Message('note_on' if appui else 'note_off',
                                            note=n, velocity=90 if appui else 0)))
        gauche, melodie = lh, mel
        t += duree
    for i, n in enumerate(sorted(set(gauche) | {melodie})):
        evts.append((t, i, mido.Message('note_off', note=n, velocity=0)))

    precedent = 0
    for tick, _, m in sorted(evts, key=lambda e: (e[0], e[1])):
        p.append(m.copy(time=tick - precedent))
        precedent = tick
    p.append(mido.MetaMessage('end_of_track', time=0))
    chemin = MIDI_DIR / f'{cle}_clavier.mid'
    f.save(chemin)
    return chemin


def rearticuler(chemin):
    """Pour la partition seulement : coupe les notes tenues d'un accord a
    l'autre (notes communes jouees liees) a chaque nouvelle attaque de leur
    piste. Importees telles quelles, MuseScore en fait des voix, liaisons et
    silences illisibles. Les instants d'attaque restent les memes : la synchro
    n'est pas touchee. Ce qu'on entend (capture) garde le jeu lie."""
    f = mido.MidiFile(chemin)
    for i, piste in enumerate(f.tracks):
        evts, t = [], 0
        for m in piste:
            t += m.time
            evts.append((t, m))
        attaques = sorted({t for t, m in evts if m.type == 'note_on' and m.velocity > 0})
        if not attaques:
            continue
        tenues, nouveaux = {}, []       # note -> tick d'attaque
        for t, m in evts:
            if m.type == 'note_on' and m.velocity > 0:
                # avant d'attaquer a t, recouper les notes tenues depuis avant t
                for n, debut in list(tenues.items()):
                    if debut < t:
                        nouveaux.append((t, 0, mido.Message('note_off', channel=m.channel, note=n, velocity=0)))
                        nouveaux.append((t, 1, m.copy(note=n, velocity=m.velocity)))
                        tenues[n] = t
                if m.note not in tenues:
                    tenues[m.note] = t
                    nouveaux.append((t, 1, m))
            elif m.type == 'note_off' or (m.type == 'note_on' and m.velocity == 0):
                if tenues.pop(m.note, None) is not None:
                    nouveaux.append((t, 0, m))
            else:
                nouveaux.append((t, 0 if m.type != 'end_of_track' else 2, m))
        nouveaux.sort(key=lambda e: (e[0], e[1]))
        piste.clear()
        precedent = 0
        for t, _, m in nouveaux:
            piste.append(m.copy(time=t - precedent))
            precedent = t
        f.tracks[i] = piste
    f.save(chemin)


NOMS_PORTEES = {'Grand Orgue': ('Grand Orgue', 'G.O.'), 'cit': ('Récit', 'Réc.'),
                'dale': ('Pédale', 'Péd.')}


def nommer_portees(racine):
    """MuseScore lit mal les accents des noms de piste MIDI et ajoute
    « Piano, » : on remet les noms des claviers."""
    for sp in racine.iter('score-part'):
        nom = sp.find('part-name')
        for motif, (long, court) in NOMS_PORTEES.items():
            if nom is not None and motif in (nom.text or ''):
                nom.text = long
                abr = sp.find('part-abbreviation')
                if abr is not None:
                    abr.text = court


def ajouter_degres(xml_path, etiquettes):
    """Paroles sous la portee de pedale : ligne 1 = degre, ligne 2 = accord.
    Une etiquette par note de pedale (la basse automatique ne rejoue la
    pedale qu'a un changement de fondamentale)."""
    raw = xml_path.read_text(encoding='utf-8')
    m = re.search(r'<score-partwise\b', raw)
    entete = raw[:m.start()] if m else '<?xml version="1.0" encoding="UTF-8"?>\n'
    arbre = ET.parse(xml_path)
    racine = arbre.getroot()
    nommer_portees(racine)

    noms = {sp.get('id'): (sp.findtext('part-name') or '')
            for sp in racine.iter('score-part')}
    parties = racine.findall('part')
    pedale = next((pt for pt in parties if 'dale' in noms.get(pt.get('id'), '')), parties[-1])

    notes = []
    for note in pedale.iter('note'):
        if note.find('pitch') is None or note.find('chord') is not None:
            continue
        ties = {tie.get('type') for tie in note.findall('tie')}
        if 'stop' in ties:              # suite liee d'une note deja etiquetee
            continue
        notes.append(note)
    if len(notes) != len(etiquettes):
        raise RuntimeError(f'{xml_path.name} : {len(notes)} notes de pédale dans la '
                           f'partition, {len(etiquettes)} accords')

    for note, (degre, nom) in zip(notes, etiquettes):
        for numero, texte in ((1, degre), (2, nom)):
            lyr = ET.SubElement(note, 'lyric', number=str(numero), placement='below')
            ET.SubElement(lyr, 'syllabic').text = 'single'
            ET.SubElement(lyr, 'text').text = texte
    # l'ordre des enfants de <note> est impose par le schema : <lyric> va
    # apres <notations>, ce que SubElement respecte puisqu'il ajoute a la fin
    xml_path.write_text(entete + ET.tostring(racine, encoding='unicode'), encoding='utf-8')
    return len(notes)


def construire(cle):
    ex = EXERCICES[cle]
    tonalite = lire_tonalite(ex['tonalite'])
    clavier = composer(cle, ex)
    sortie = MIDI_DIR / f'{cle}.mid'
    accords = rendre(clavier, sortie, tonalite)
    attendus = [d for d, *_ in ex['accords']]
    rearticuler(sortie)
    lus = [a.degre for _, _, a in accords]
    print(f'{cle} : {clavier.name} -> {sortie.name}')
    print('  pédale :', ' '.join(f'{a.degre}' for _, _, a in accords))
    if len(lus) > len(attendus) or any(d not in attendus for d in lus):
        raise RuntimeError(f'degrés inattendus : {lus}')
    n, duree, mesures, *_ = build_one(cle)
    k = ajouter_degres(SCORES_DIR / f'{cle}.musicxml',
                       [(a.degre, chiffrage_court(a)) for _, _, a in accords])
    print(f'  partition : {n} attaques, {mesures} mesures, {duree:.1f} s, {k} degrés')


def main(argv):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    cles = argv[1:] or list(EXERCICES)
    for cle in cles:
        construire(cle)


if __name__ == '__main__':
    main(sys.argv)
