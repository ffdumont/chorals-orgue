"""
Reglages propres a la machine, regroupes ici pour que les scripts n'aient
aucun chemin ni nom de port en dur.

- REPO, ASSETS, MIDI_DIR, ... : deduits de l'emplacement de ce fichier,
  quel que soit le dossier ou le depot est clone.
- ffmpeg() et musescore() : trouves par le PATH, sinon a leur emplacement
  d'installation habituel. Variables d'environnement FFMPEG et MUSESCORE
  pour forcer un autre chemin.
- port_loopmidi() : le premier port de sortie dont le nom commence par
  "loopMIDI Port". Son numero ("loopMIDI Port 1", "loopMIDI Port 2", ...)
  change selon l'ordre dans lequel Windows enumere les ports : ne jamais
  l'ecrire en dur. Variable d'environnement LOOPMIDI_PORT pour forcer un nom.
"""
import glob
import os
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ASSETS = REPO / 'assets'
MIDI_DIR = ASSETS / 'midi'
AUDIO_DIR = ASSETS / 'audio'
VIDEO_DIR = ASSETS / 'video'
SYNC_DIR = ASSETS / 'sync'
SCORES_DIR = ASSETS / 'scores'

PREFIXE_PORT = 'loopMIDI Port'


def _outil(variable, noms, emplacements):
    chemin = os.environ.get(variable)
    if chemin:
        return chemin
    for nom in noms:
        trouve = shutil.which(nom)
        if trouve:
            return trouve
    for e in emplacements:
        e = os.path.expandvars(e)
        for t in sorted(glob.glob(e), reverse=True):    # version la plus recente d'abord
            return str(Path(t))
    raise FileNotFoundError(
        f'{noms[0]} introuvable : ni dans le PATH, ni dans {emplacements}. '
        f'Installer, ou definir la variable {variable}.')


def ffmpeg():
    """Chemin de ffmpeg.exe (winget Gyan.FFmpeg.Essentials le met dans le PATH)."""
    # Repli : une console ouverte avant l'installation n'a pas encore le PATH a jour.
    return _outil('FFMPEG', ['ffmpeg'], [
        r'%LOCALAPPDATA%/Microsoft/WinGet/Links/ffmpeg.exe',
        r'%LOCALAPPDATA%/Microsoft/WinGet/Packages/Gyan.FFmpeg*/*/bin/ffmpeg.exe',
    ])


def musescore():
    """Chemin de MuseScore4.exe (winget Musescore.Musescore)."""
    return _outil('MUSESCORE', ['MuseScore4'],
                  [r'C:/Program Files/MuseScore 4/bin/MuseScore4.exe'])


def port_loopmidi():
    """Nom du port de sortie loopMIDI, cherche par prefixe."""
    import mido
    force = os.environ.get('LOOPMIDI_PORT')
    noms = mido.get_output_names()
    if force:
        return force
    for n in noms:
        if n.startswith(PREFIXE_PORT):
            return n
    raise RuntimeError(f'Aucun port "{PREFIXE_PORT}" parmi les sorties MIDI : {noms}')


def ouvrir_port_loopmidi():
    """Ouvre et renvoie la sortie mido vers le port loopMIDI."""
    import mido
    return mido.open_output(port_loopmidi())


MOTIF_CLAVIER = 'KONTROL'


def port_clavier(motif=None):
    """Nom du port d'entree du clavier MIDI (Komplete Kontrol par defaut),
    cherche par motif sans tenir compte de la casse. Variable d'environnement
    CLAVIER_PORT pour forcer un nom exact."""
    import mido
    force = os.environ.get('CLAVIER_PORT')
    if force:
        return force
    motif = motif or MOTIF_CLAVIER
    noms = mido.get_input_names()
    for n in noms:
        if motif.lower() in n.lower():
            return n
    raise RuntimeError(
        f'Aucune entree MIDI contenant "{motif}". Entrees disponibles : {noms}. '
        f'Brancher le clavier, ou definir la variable CLAVIER_PORT.')
