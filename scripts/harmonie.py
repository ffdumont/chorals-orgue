"""
Assistant d'harmonie temps reel entre un clavier MIDI (Komplete Kontrol 61)
et GrandOrgue (orgue de Saint-Jean-de-Luz, choeur).

- Partage du clavier : main droite (>= split) -> Grand Orgue (canal 2),
  main gauche (< split) -> Recit (canal 3), ou Grand Orgue avec --gauche-go.
- Pedalier automatique : la fondamentale de l'accord tenu a gauche est
  jouee a la Pedale (canal 1), dans l'octave grave do 36 -> si 47.
- Reconnaissance d'accords affichee en console (nom, renversement, degre).
- Pedale d'expression du clavier (CC 11) -> boite expressive du Recit.

Usage :
    uv run scripts/harmonie.py --list
    uv run scripts/harmonie.py --tonalite do
    uv run scripts/harmonie.py --tonalite re-mineur --basse reelle
    uv run scripts/harmonie.py --gauche-go          # tant que le Recit n'est pas mappe
    uv run scripts/harmonie.py --learn-recit        # aide au MIDI-learn du Recit
    uv run scripts/harmonie.py --selftest
    uv run scripts/harmonie.py --midi assets/midi/harmonie_do_clavier.mid --tonalite do
    uv run scripts/harmonie.py --rendre entree.mid sortie.mid --tonalite do

La logique d'analyse (analyser, BasseAuto, lire_tonalite) est faite de
fonctions pures, testables sans materiel (--selftest).
"""
import argparse
import re
import sys
import time
import unicodedata
from dataclasses import dataclass

# ------------------------------------------------------------------ reglages
SPLIT = 60              # do central : en dessous -> main gauche
CANAL_PEDALE = 0        # canal MIDI 1
CANAL_GO = 1            # canal MIDI 2
CANAL_RECIT = 2         # canal MIDI 3
PEDALE_BAS = 36         # do grave du pedalier : la basse est placee dans [36, 47]
VELOCITE = 100
CC_EXPRESSION = 11      # pedale d'expression du clavier
BOITE_RECIT = 'right'   # CC 61 = Enclosure017 = boite du Recit expressif (ODF SJDL)

# Registration de depart : une flute par division
PRESET_HARMONIE = ['GO_flute_harmonique8', 'REC_flute8', 'PED_soubasse16']

# ------------------------------------------------------------------ noms de notes
LETTRES = ['do', 'ré', 'mi', 'fa', 'sol', 'la', 'si']
PC_LETTRE = [0, 2, 4, 5, 7, 9, 11]
ALTERATIONS = {-2: '♭♭', -1: '♭', 0: '', 1: '♯', 2: '♯♯'}
# Orthographe par defaut (hors tonalite) : (lettre, alteration) pour chaque classe de hauteur
ORTHO_DEFAUT = [(0, 0), (0, 1), (1, 0), (2, -1), (2, 0), (3, 0),
                (3, 1), (4, 0), (5, -1), (5, 0), (6, -1), (6, 0)]

GAMME_MAJEURE = [0, 2, 4, 5, 7, 9, 11]
GAMME_MINEURE = [0, 2, 3, 5, 7, 8, 11]          # mineur harmonique
SEPTIEME_NATURELLE = 10                          # 7e degre du mineur naturel (VII)
ROMAINS = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII']


def nom_note(lettre, alteration):
    return LETTRES[lettre] + ALTERATIONS.get(alteration, '?')


def epeler(pc, lettre):
    """Alteration a appliquer a `lettre` pour obtenir la classe de hauteur pc."""
    return (pc - PC_LETTRE[lettre] + 6) % 12 - 6


@dataclass(frozen=True)
class Tonalite:
    tonique: int        # classe de hauteur
    lettre: int         # lettre de la tonique (0 = do ... 6 = si)
    mineur: bool

    @property
    def nom(self):
        alt = epeler(self.tonique, self.lettre)
        return f"{nom_note(self.lettre, alt)} {'mineur' if self.mineur else 'majeur'}"

    def degres(self):
        """{classe de hauteur relative a la tonique: (indice de degre, lettre)}.
        En mineur : mineur harmonique + 7e degre naturel (VII et vii° acceptes)."""
        gamme = GAMME_MINEURE if self.mineur else GAMME_MAJEURE
        d = {iv: (i, (self.lettre + i) % 7) for i, iv in enumerate(gamme)}
        if self.mineur:
            d[SEPTIEME_NATURELLE] = (6, (self.lettre + 6) % 7)
        return d

    def orthographe(self, pc):
        """(lettre, alteration) de pc : selon la gamme si diatonique, sinon par defaut."""
        d = self.degres().get((pc - self.tonique) % 12)
        if d:
            return d[1], epeler(pc, d[1])
        return ORTHO_DEFAUT[pc]


def _sans_accents(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s)
                   if unicodedata.category(c) != 'Mn')


def lire_tonalite(texte):
    """'do', 'sol', 're-mineur', 'ré mineur', 'sib', 'fa#', 'mi-bemol', 'la-m'...
    -> Tonalite. Leve ValueError si illisible."""
    t = _sans_accents(texte).lower().replace('♭', 'b').replace('♯', '#')
    mots = [m for m in re.split(r'[-_\s]+', t) if m]
    if not mots:
        raise ValueError('tonalité vide')
    m = re.fullmatch(r'(do|re|mi|fa|sol|la|si)(#|b|diese|bemol)?', mots[0])
    if not m:
        raise ValueError(f'tonalité illisible : {texte!r}')
    lettre = ['do', 're', 'mi', 'fa', 'sol', 'la', 'si'].index(m.group(1))
    alt = {None: 0, '#': 1, 'diese': 1, 'b': -1, 'bemol': -1}[m.group(2)]
    mineur = False
    for mot in mots[1:]:
        if mot in ('diese', '#'):
            alt = 1
        elif mot in ('bemol', 'b'):
            alt = -1
        elif mot in ('mineur', 'min', 'm'):
            mineur = True
        elif mot in ('majeur', 'maj'):
            mineur = False
        else:
            raise ValueError(f'tonalité illisible : {texte!r} (mot inconnu {mot!r})')
    return Tonalite((PC_LETTRE[lettre] + alt) % 12, lettre, mineur)


# ------------------------------------------------------------------ accords
# (qualite, {intervalle en demi-tons: rang de la note en degres conjoints},
#  majuscule pour le chiffrage, suffixe du chiffrage)
# Le rang (0 = fondamentale, 2 = tierce, 4 = quinte, 6 = septieme) sert a
# l'orthographe des notes et au renversement.
QUALITES = [
    ('majeur',                {0: 0, 4: 2, 7: 4},        True,  ''),
    ('mineur',                {0: 0, 3: 2, 7: 4},        False, ''),
    ('diminué',               {0: 0, 3: 2, 6: 4},        False, '°'),
    ('augmenté',              {0: 0, 4: 2, 8: 4},        True,  '+'),
    ('septième de dominante', {0: 0, 4: 2, 7: 4, 10: 6}, True,  '7'),
    ('majeur septième',       {0: 0, 4: 2, 7: 4, 11: 6}, True,  'maj7'),
    ('mineur septième',       {0: 0, 3: 2, 7: 4, 10: 6}, False, '7'),
    ('demi-diminué',          {0: 0, 3: 2, 6: 4, 10: 6}, False, 'ø7'),
    ('septième diminuée',     {0: 0, 3: 2, 6: 4, 9: 6},  False, '°7'),
    ('sus2',                  {0: 0, 2: 1, 7: 4},        True,  'sus2'),
    ('sus4',                  {0: 0, 5: 3, 7: 4},        True,  'sus4'),
    ('septième sans quinte',  {0: 0, 4: 2, 10: 6},       True,  '7'),
    ('sixte ajoutée',         {0: 0, 4: 2, 7: 4, 9: 5},  True,  '6'),
]
_FORMES = {frozenset(rangs): (nom, rangs, maj, chiffre)
           for nom, rangs, maj, chiffre in QUALITES}

RENVERSEMENTS = {0: 'état fondamental', 2: '1er renversement',
                 4: '2e renversement', 6: '3e renversement',
                 1: 'basse sur la seconde', 3: 'basse sur la quarte',
                 5: 'basse sur la sixte'}

INTERVALLES = {0: 'unisson / octave', 1: 'seconde mineure', 2: 'seconde majeure',
               3: 'tierce mineure', 4: 'tierce majeure', 5: 'quarte juste',
               6: 'triton', 7: 'quinte juste', 8: 'sixte mineure',
               9: 'sixte majeure', 10: 'septième mineure', 11: 'septième majeure'}


@dataclass
class Accord:
    notes: tuple            # notes MIDI tenues, triees
    basse: int              # note MIDI la plus grave
    reconnu: bool
    fondamentale: int = None    # classe de hauteur (si reconnu)
    nom: str = ''               # 'Sol', 'Mi♭'...
    qualite: str = ''
    renversement: str = ''
    degre: str = None           # 'V7', 'vii°'... ou None (hors tonalite / sans tonalite)
    texte: str = ''


def analyser(notes, tonalite=None):
    """notes : notes MIDI tenues (iterable). Renvoie un Accord, ou None si vide.
    Les cas ambigus (la-do-mi-sol = la m7 ou do6) sont lus avec la basse
    comme fondamentale si possible."""
    notes = tuple(sorted(set(notes)))
    if not notes:
        return None
    basse = notes[0]
    pcs = {n % 12 for n in notes}
    b = basse % 12
    ortho = tonalite.orthographe if tonalite else (lambda pc: ORTHO_DEFAUT[pc])

    if len(pcs) >= 3:
        # la basse d'abord, puis les autres notes en montant depuis la basse
        for racine in sorted(pcs, key=lambda p: (p - b) % 12):
            forme = frozenset((p - racine) % 12 for p in pcs)
            if forme not in _FORMES:
                continue
            qualite, rangs, majuscule, chiffre = _FORMES[forme]
            lettre, alt = ortho(racine)
            nom = nom_note(lettre, alt).capitalize()
            renv = RENVERSEMENTS[rangs[(b - racine) % 12]]
            texte = f'{nom} {qualite} — {renv}'
            degre = None
            if tonalite:
                degre = _degre(tonalite, racine, pcs, majuscule, chiffre)
                texte += (f'   [{degre} en {tonalite.nom}]' if degre
                          else '   [hors tonalité]')
            return Accord(notes, basse, True, racine, nom, qualite, renv, degre, texte)

    # intervalle, note seule ou accord non reconnu
    noms = ' – '.join(nom_note(*ortho(p))
                      for p in sorted(pcs, key=lambda p: (p - b) % 12))
    if len(pcs) == 1:
        texte = f'{noms}  (note seule)'
    elif len(pcs) == 2:
        autre = max(pcs, key=lambda p: (p - b) % 12)
        texte = f'{noms}  ({INTERVALLES[(autre - b) % 12]})'
    else:
        texte = f'{noms}  (accord non reconnu)'
    return Accord(notes, basse, False, texte=texte)


def _degre(tonalite, racine, pcs, majuscule, chiffre):
    """Chiffrage en romains si toutes les notes sont dans la tonalite, sinon None."""
    degres = tonalite.degres()
    if any((p - tonalite.tonique) % 12 not in degres for p in pcs):
        return None
    indice = degres[(racine - tonalite.tonique) % 12][0]
    romain = ROMAINS[indice]
    return (romain if majuscule else romain.lower()) + chiffre


# ------------------------------------------------------------------ basse automatique
class BasseAuto:
    """Decide de la note de pedale a partir des notes de la main gauche.
    maj() renvoie la liste des messages a envoyer : [('note_off', n), ('note_on', m)]."""

    def __init__(self, mode='fondamentale', bas=PEDALE_BAS):
        self.mode = mode        # 'fondamentale' ou 'reelle'
        self.bas = bas
        self.note = None        # note de pedale actuellement tenue

    def cible(self, notes, accord):
        if not notes:
            return None                     # plus rien a gauche : on relache
        if accord is None or not accord.reconnu:
            return self.note                # intervalle / non reconnu : on garde
        pc = accord.fondamentale if self.mode == 'fondamentale' else accord.basse % 12
        return self.bas + pc

    def maj(self, notes, accord):
        c = self.cible(notes, accord)
        if c == self.note:
            return []
        ev = []
        if self.note is not None:
            ev.append(('note_off', self.note))
        if c is not None:
            ev.append(('note_on', c))
        self.note = c
        return ev


# ------------------------------------------------------------------ routage temps reel
class Assistant:
    """Recoit les messages du clavier et les route vers GrandOrgue.
    Envoie d'abord, affiche ensuite."""

    def __init__(self, out, stops=None, split=SPLIT, canal_gauche=CANAL_RECIT,
                 basse=None, tonalite=None, cc_expression=(CC_EXPRESSION,),
                 boite=BOITE_RECIT, intervalles=False, bavard=True):
        self.out = out
        self.bavard = bavard        # False : pas d'affichage (rendu hors ligne)
        self.stops = stops
        self.split = split
        self.canal_gauche = canal_gauche
        self.basse = basse
        self.tonalite = tonalite
        self.cc_expression = set(cc_expression)
        self.boite = boite
        self.intervalles = intervalles
        self.gauche = set()
        self.tenues = set()         # (canal, note) envoyees et pas encore relachees
        self.dernier = ''

    def _note(self, type_, note, canal, velocite=VELOCITE):
        import mido
        if type_ == 'note_off':
            velocite = 0
        self.out.send(mido.Message(type_, note=note, velocity=velocite, channel=canal))
        (self.tenues.add if type_ == 'note_on' else self.tenues.discard)((canal, note))

    def recevoir(self, msg):
        if msg.type in ('note_on', 'note_off'):
            appui = msg.type == 'note_on' and msg.velocity > 0
            main_gauche = msg.note < self.split
            canal = self.canal_gauche if main_gauche else CANAL_GO
            self._note('note_on' if appui else 'note_off', msg.note, canal,
                       msg.velocity if appui else 0)
            if not main_gauche:
                return
            (self.gauche.add if appui else self.gauche.discard)(msg.note)
            accord = analyser(self.gauche, self.tonalite)
            if self.basse:
                for type_, n in self.basse.maj(self.gauche, accord):
                    self._note(type_, n, CANAL_PEDALE)
            self._afficher(accord, appui)
        elif msg.type == 'control_change' and msg.control in self.cc_expression:
            if self.stops:
                self.stops.set_enclosure(self.boite, msg.value)
        # autres messages (molettes, sustain, aftertouch, horloge...) : ignores

    def _afficher(self, accord, appui):
        if accord is None:
            self.dernier = ''
            return
        # on n'affiche qu'a l'appui : relacher un accord note par note ne doit
        # pas faire defiler les accords intermediaires
        if not appui:
            return
        if not accord.reconnu and len({n % 12 for n in accord.notes}) < 3 \
                and not self.intervalles:
            return
        if accord.texte != self.dernier:
            if self.bavard:
                print(accord.texte, flush=True)
            self.dernier = accord.texte

    def tout_couper(self):
        import mido
        for canal, note in list(self.tenues):
            self.out.send(mido.Message('note_off', note=note, velocity=0, channel=canal))
        self.tenues.clear()
        for canal in (CANAL_PEDALE, CANAL_GO, CANAL_RECIT):
            self.out.send(mido.Message('control_change', control=123, value=0, channel=canal))
        if self.basse:
            self.basse.note = None
        self.gauche.clear()


# ------------------------------------------------------------------ sans clavier : fichier MIDI
# Un fichier MIDI « joue au clavier » (une seule portee de notes, main gauche
# sous le partage, main droite au-dessus, canal indifferent) remplace le
# Komplete Kontrol. Deux usages :
#   - simuler() : en direct vers GrandOrgue, comme si on jouait (capture video) ;
#   - rendre()  : hors ligne, ecrit le resultat a 3 portees (GO / Recit / Pedale)
#                 qui sert de partition et de base a la synchro.

class _Collecteur:
    """Tient lieu de port de sortie : garde les messages au lieu de les envoyer."""

    def __init__(self):
        self.messages = []

    def send(self, msg):
        self.messages.append(msg)


def _sans_eclairs(msgs):
    """Retire les notes allumees puis eteintes dans le meme instant : un etat
    intermediaire de la main gauche (ex. si-re-fa avant le sol de V7) peut
    faire changer la pedale pendant 0 ms. Inaudible en direct, mais ces notes
    de duree nulle n'ont rien a faire dans une partition."""
    garde = list(msgs)
    i = 0
    while i < len(garde):
        m = garde[i]
        if m.type == 'note_on' and m.velocity > 0:
            j = next((j for j in range(i + 1, len(garde))
                      if garde[j].type in ('note_on', 'note_off')
                      and garde[j].channel == m.channel and garde[j].note == m.note), None)
            if j is not None and (garde[j].type == 'note_off' or garde[j].velocity == 0):
                del garde[j]
                del garde[i]
                continue
        i += 1
    return garde


def _relachements_d_abord(msgs):
    """Dans un meme instant : relacher avant d'appuyer (jeu lie)."""
    return sorted(msgs, key=lambda m: m.type == 'note_on' and m.velocity > 0)


NOMS_PISTES = {CANAL_GO: 'Grand Orgue', CANAL_RECIT: 'Récit', CANAL_PEDALE: 'Pédale'}


def rendre(entree, sortie=None, tonalite=None, basse='fondamentale',
           canal_gauche=CANAL_RECIT, split=SPLIT):
    """Fait passer le fichier `entree` (chemin ou mido.MidiFile) dans
    l'assistant, sans materiel. Ecrit `sortie` (si donne) : une piste par
    clavier, memes ticks et meme tempo que l'entree.
    Renvoie [(tick, note de pedale, Accord)] pour chaque nouvelle note de pedale."""
    import mido
    src = entree if isinstance(entree, mido.MidiFile) else mido.MidiFile(entree)
    col = _Collecteur()
    assistant = Assistant(col, split=split, canal_gauche=canal_gauche,
                          basse=BasseAuto(basse) if basse else None,
                          tonalite=tonalite, bavard=False)

    par_tick, metas, tick = {}, [], 0
    for msg in mido.merge_tracks(src.tracks):
        tick += msg.time
        if msg.type in ('note_on', 'note_off'):
            par_tick.setdefault(tick, []).append(msg)
        elif msg.type in ('set_tempo', 'time_signature', 'key_signature'):
            metas.append((tick, msg))

    produits, accords = [], []
    for tick in sorted(par_tick):
        avant = len(col.messages)
        for msg in _relachements_d_abord(par_tick[tick]):
            assistant.recevoir(msg)
        nouveaux = _sans_eclairs(col.messages[avant:])
        produits += [(tick, m) for m in nouveaux]
        for m in nouveaux:
            if m.channel == CANAL_PEDALE and m.type == 'note_on' and m.velocity > 0:
                accords.append((tick, m.note, analyser(assistant.gauche, tonalite)))

    if sortie:
        out = mido.MidiFile(ticks_per_beat=src.ticks_per_beat)
        out.tracks.append(_piste(metas, 'Tempo'))
        canaux = [CANAL_GO, CANAL_RECIT, CANAL_PEDALE]
        for canal in canaux:
            evts = [(t, m) for t, m in produits if m.channel == canal]
            if evts:
                out.tracks.append(_piste(evts, NOMS_PISTES[canal]))
        out.save(sortie)
    return accords


def _piste(evts, nom):
    """[(tick absolu, msg)] -> MidiTrack en temps relatifs."""
    import mido
    piste = mido.MidiTrack([mido.MetaMessage('track_name', name=nom, time=0)])
    precedent = 0
    for t, m in evts:
        piste.append(m.copy(time=t - precedent))
        precedent = t
    piste.append(mido.MetaMessage('end_of_track', time=0))
    return piste


def simuler(chemin, assistant):
    """Joue le fichier en temps reel a travers l'assistant (vers GrandOrgue)."""
    import mido
    for msg in mido.MidiFile(chemin).play():
        if msg.type in ('note_on', 'note_off'):
            assistant.recevoir(msg)


def chiffrage_court(accord):
    """'Sol7', 'La m', 'Si°'... pour une etiquette sous la partition."""
    suffixes = {'majeur': '', 'mineur': ' m', 'diminué': '°', 'augmenté': '+',
                'septième de dominante': '7', 'majeur septième': ' maj7',
                'mineur septième': ' m7', 'demi-diminué': ' ø7',
                'septième diminuée': '°7', 'sus2': ' sus2', 'sus4': ' sus4',
                'septième sans quinte': '7', 'sixte ajoutée': ' 6'}
    return accord.nom + suffixes.get(accord.qualite, '')


# ------------------------------------------------------------------ commandes
def lister_ports():
    import mido
    from environnement import port_clavier, port_loopmidi
    try:
        clavier = port_clavier()
    except RuntimeError:
        clavier = None
    try:
        sortie = port_loopmidi()
    except RuntimeError:
        sortie = None
    print('Entrées MIDI :')
    for n in mido.get_input_names():
        print(f"  {'*' if n == clavier else ' '} {n}")
    print('Sorties MIDI :')
    for n in mido.get_output_names():
        print(f"  {'*' if n == sortie else ' '} {n}")
    print('(* = port choisi par défaut)')


def registration(stops, preset):
    from stops_control_sjdl import PRESETS, PRESET_COUPLERS
    if preset == 'aucun':
        return
    jeux = PRESET_HARMONIE if preset == 'harmonie' else PRESETS[preset]
    print(f'Registration "{preset}" : {", ".join(jeux)}')
    stops.reset()           # A.G. + boites ouvertes
    stops.toggle_many(jeux)
    for c in PRESET_COUPLERS.get(preset, []):
        stops.toggle_coupler(c)
        time.sleep(0.05)


def learn_recit():
    """Envoie un do 4 sur le canal 3 toutes les 1,5 s, pendant le MIDI-learn
    du clavier Recit dans GrandOrgue."""
    import mido
    from environnement import ouvrir_port_loopmidi
    out = ouvrir_port_loopmidi()
    print(f'Envoi d\'un do (note 60) sur le canal MIDI 3 vers "{out.name}" '
          f'toutes les 1,5 s. Ctrl+C pour arrêter.')
    try:
        while True:
            out.send(mido.Message('note_on', note=60, velocity=VELOCITE, channel=CANAL_RECIT))
            time.sleep(0.4)
            out.send(mido.Message('note_off', note=60, velocity=0, channel=CANAL_RECIT))
            time.sleep(1.1)
    except KeyboardInterrupt:
        out.send(mido.Message('control_change', control=123, value=0, channel=CANAL_RECIT))
        print('\nArrêt.')
    finally:
        out.close()


def jouer(args):
    import mido
    from environnement import port_clavier, port_loopmidi
    from stops_control_sjdl import Stops

    tonalite = lire_tonalite(args.tonalite) if args.tonalite else None
    entree = f'fichier {args.midi}' if args.midi else port_clavier(args.clavier)
    sortie = port_loopmidi()
    out = mido.open_output(sortie)
    stops = Stops(out)
    registration(stops, args.stops)

    assistant = Assistant(
        out, stops=stops, split=args.split,
        canal_gauche=CANAL_GO if args.gauche_go else CANAL_RECIT,
        basse=None if args.sans_pedale else BasseAuto(args.basse),
        tonalite=tonalite, cc_expression=args.cc_expression,
        boite=args.boite, intervalles=args.intervalles)

    gauche = 'Grand Orgue (repli --gauche-go)' if args.gauche_go else 'Récit'
    pedale = 'aucune' if args.sans_pedale else f'basse {args.basse}'
    print(f'{entree}  ->  {sortie}')
    print(f'Partage à la note {args.split} : gauche -> {gauche}, droite -> Grand Orgue ; '
          f'pédale : {pedale}' + (f' ; tonalité : {tonalite.nom}' if tonalite else ''))
    print('Ctrl+C pour quitter.\n')

    if args.midi:
        try:
            simuler(args.midi, assistant)
            time.sleep(1.0)
        except KeyboardInterrupt:
            pass
        finally:
            assistant.tout_couper()
            out.close()
            print('\nFin du fichier : toutes les notes coupées.')
        return

    # Mode callback : le traitement se fait a la reception, dans le thread de
    # rtmidi, sans file d'attente. La boucle principale ne fait que dormir, ce
    # qui laisse Ctrl+C fonctionner sous Windows (un receive() bloquant ne
    # l'interromprait pas).
    inp = mido.open_input(entree, callback=assistant.recevoir)
    try:
        while True:
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        inp.close()                 # plus aucun message entrant
        assistant.tout_couper()
        out.close()
        print('\nArrêt : toutes les notes coupées.')


# ------------------------------------------------------------------ autotest
def selftest():
    do, la_m = lire_tonalite('do'), lire_tonalite('la-mineur')
    cas = [
        # (notes, tonalite, nom, qualite, renversement, degre)
        ((48, 52, 55), do, 'Do', 'majeur', 'état fondamental', 'I'),
        ((40, 43, 48), do, 'Do', 'majeur', '1er renversement', 'I'),
        ((43, 47, 50, 53), do, 'Sol', 'septième de dominante', 'état fondamental', 'V7'),
        ((45, 48, 52), do, 'La', 'mineur', 'état fondamental', 'vi'),
        ((47, 50, 53), do, 'Si', 'diminué', 'état fondamental', 'vii°'),
        ((45, 48, 52, 55), None, 'La', 'mineur septième', 'état fondamental', None),
        ((48, 52, 55, 57), do, 'Do', 'sixte ajoutée', 'état fondamental', 'I6'),
        ((40, 44, 47), la_m, 'Mi', 'majeur', 'état fondamental', 'V'),
        ((44, 47, 50), la_m, 'Sol♯', 'diminué', 'état fondamental', 'vii°'),
        ((43, 47, 50), la_m, 'Sol', 'majeur', 'état fondamental', 'VII'),
        ((50, 54, 57), do, 'Ré', 'majeur', 'état fondamental', None),
        ((43, 48, 52), do, 'Do', 'majeur', '2e renversement', 'I'),
        ((41, 43, 47, 50), do, 'Sol', 'septième de dominante', '3e renversement', 'V7'),
        ((46, 50, 53), lire_tonalite('sib'), 'Si♭', 'majeur', 'état fondamental', 'I'),
        ((50, 53, 57), lire_tonalite('re-mineur'), 'Ré', 'mineur', 'état fondamental', 'i'),
        ((45, 49, 52, 55), lire_tonalite('ré mineur'), 'La', 'septième de dominante',
         'état fondamental', 'V7'),
        ((48, 50, 55), None, 'Do', 'sus2', 'état fondamental', None),
    ]
    echecs = 0
    for notes, ton, nom, qualite, renv, degre in cas:
        a = analyser(notes, ton)
        ok = (a.reconnu and a.nom == nom and a.qualite == qualite
              and a.renversement == renv and a.degre == degre)
        echecs += not ok
        print(f"{'ok  ' if ok else 'ECHEC'} {notes}  ->  {a.texte}"
              + ('' if ok else f'   (attendu : {nom} {qualite}, {renv}, {degre})'))

    # intervalle de 2 notes : non reconnu, pas de fondamentale
    a = analyser((48, 52), do)
    ok = not a.reconnu and a.fondamentale is None and 'tierce majeure' in a.texte
    echecs += not ok
    print(f"{'ok  ' if ok else 'ECHEC'} (48, 52)  ->  {a.texte}")

    # tonalites
    for texte, nom in [('sol', 'sol majeur'), ('re-mineur', 'ré mineur'), ('fa#', 'fa♯ majeur'),
                       ('mi-bemol', 'mi♭ majeur'), ('Sib', 'si♭ majeur'), ('la m', 'la mineur')]:
        ok = lire_tonalite(texte).nom == nom
        echecs += not ok
        print(f"{'ok  ' if ok else 'ECHEC'} tonalité {texte!r}  ->  {lire_tonalite(texte).nom}")

    # basse automatique : I - IV - V - I en do, accords poses et leves note par note
    basse = BasseAuto()
    gauche, sons, tenue = set(), [], None
    suite = [(48, 52, 55), (48, 53, 57), (47, 50, 55), (48, 52, 55)]
    for accord in suite:
        for n in sorted(gauche - set(accord)):          # on leve les notes en trop
            gauche.discard(n)
            for t, p in basse.maj(gauche, analyser(gauche, do)):
                tenue = p if t == 'note_on' else None
                sons.append((t, p))
        for n in accord:                                 # on pose les nouvelles
            gauche.add(n)
            for t, p in basse.maj(gauche, analyser(gauche, do)):
                tenue = p if t == 'note_on' else None
                sons.append((t, p))
    for n in sorted(gauche):
        gauche.discard(n)
        for t, p in basse.maj(gauche, analyser(gauche, do)):
            sons.append((t, p))
    jouees = [p for t, p in sons if t == 'note_on']
    ons = sum(t == 'note_on' for t, _ in sons)
    offs = sum(t == 'note_off' for t, _ in sons)
    ok = jouees == [36, 41, 43, 36] and ons == offs and basse.note is None
    echecs += not ok
    print(f"{'ok  ' if ok else 'ECHEC'} I-IV-V-I en do : pédale {jouees}, "
          f"{ons} note_on / {offs} note_off")

    # basse reelle : 1er renversement de do -> mi a la pedale
    b = BasseAuto('reelle')
    ev = b.maj({40, 43, 48}, analyser((40, 43, 48)))
    ok = ev == [('note_on', 40)]
    echecs += not ok
    print(f"{'ok  ' if ok else 'ECHEC'} basse réelle, do 1er renv. -> {ev}")

    # rendu hors ligne : ii -> V7 -> I en do, main droite re-sol-do ; le si
    # pose avant le sol fait passer la gauche par si-re-fa (vii°) : la pedale
    # si qui en resulte dure 0 tick et doit disparaitre du rendu.
    import mido
    f = mido.MidiFile(ticks_per_beat=480)
    p = mido.MidiTrack()
    f.tracks.append(p)
    def on(n, t=0): p.append(mido.Message('note_on', note=n, velocity=90, time=t))
    def off(n, t=0): p.append(mido.Message('note_off', note=n, velocity=0, time=t))
    for n in (50, 53, 57, 74): on(n)
    off(57, 960); off(74); on(47); on(55); on(71)          # V7 : si avant sol
    off(47, 960); off(50); off(53); off(71); on(48); on(52); on(72)   # I (sol tenu)
    for n in (48, 52, 55, 72): off(n, 960 if n == 48 else 0)
    acc = rendre(f, None, do)
    pedale = [(t, n) for t, n, _ in acc]
    degres = [a.degre for _, _, a in acc]
    ok = pedale == [(0, 38), (960, 43), (1920, 36)] and degres == ['ii', 'V7', 'I']
    echecs += not ok
    print(f"{'ok  ' if ok else 'ECHEC'} rendu ii-V7-I : pédale {pedale}, {degres}")

    print(f'\n{"Tout passe." if not echecs else f"{echecs} échec(s)."}')
    return echecs == 0


# ------------------------------------------------------------------ main
def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    from stops_control_sjdl import PRESETS, CC_ENCLOSURES

    ap = argparse.ArgumentParser(description="Assistant d'harmonie temps réel pour GrandOrgue")
    ap.add_argument('--list', action='store_true', help='liste les ports MIDI et quitte')
    ap.add_argument('--selftest', action='store_true', help="teste l'analyse sans matériel")
    ap.add_argument('--learn-recit', action='store_true',
                    help='envoie des notes sur le canal 3 pour le MIDI-learn du Récit')
    ap.add_argument('--tonalite', help='ex. do, sol, sib, fa#, re-mineur : affiche les degrés')
    ap.add_argument('--split', type=int, default=SPLIT,
                    help=f'note MIDI de partage (défaut {SPLIT} = do central)')
    ap.add_argument('--gauche-go', action='store_true',
                    help='main gauche au Grand Orgue (tant que le Récit n\'est pas mappé)')
    ap.add_argument('--basse', choices=['fondamentale', 'reelle'], default='fondamentale',
                    help='note envoyée à la pédale (défaut : fondamentale)')
    ap.add_argument('--sans-pedale', action='store_true', help='pas de basse automatique')
    ap.add_argument('--stops', default='harmonie',
                    choices=['harmonie', 'aucun'] + list(PRESETS),
                    help='registration de départ (défaut : harmonie = une flûte par division)')
    ap.add_argument('--clavier', help='motif du port du clavier (défaut : KONTROL)')
    ap.add_argument('--cc-expression', type=int, nargs='+', default=[CC_EXPRESSION],
                    help=f'CC de la pédale d\'expression du clavier (défaut {CC_EXPRESSION})')
    ap.add_argument('--boite', choices=list(CC_ENCLOSURES), default=BOITE_RECIT,
                    help=f'boîte expressive pilotée (défaut {BOITE_RECIT} = Récit)')
    ap.add_argument('--intervalles', action='store_true',
                    help='affiche aussi les notes seules et les intervalles')
    ap.add_argument('--midi', metavar='FICHIER',
                    help='sans clavier : joue ce .mid à travers l\'assistant, vers GrandOrgue')
    ap.add_argument('--rendre', nargs=2, metavar=('ENTREE', 'SORTIE'),
                    help='sans matériel : écrit le résultat (GO / Récit / Pédale) de ENTREE '
                         'dans SORTIE et affiche les accords')
    args = ap.parse_args()

    if args.rendre:
        import mido
        tonalite = lire_tonalite(args.tonalite) if args.tonalite else None
        entree = mido.MidiFile(args.rendre[0])
        accords = rendre(entree, args.rendre[1], tonalite,
                         None if args.sans_pedale else args.basse,
                         CANAL_GO if args.gauche_go else CANAL_RECIT, args.split)
        tempo = next((m.tempo for m in mido.merge_tracks(entree.tracks)
                      if m.type == 'set_tempo'), 500_000)
        for tick, note, accord in accords:
            t = mido.tick2second(tick, entree.ticks_per_beat, tempo)
            print(f'{t:6.2f} s  pédale {note}  {accord.texte if accord else ""}')
        print(f'-> {args.rendre[1]}')
        return
    if args.selftest:
        sys.exit(0 if selftest() else 1)
    if args.list:
        lister_ports()
        return
    if args.learn_recit:
        learn_recit()
        return
    try:
        jouer(args)
    except (RuntimeError, ValueError) as e:
        sys.exit(f'Erreur : {e}')


if __name__ == '__main__':
    main()
