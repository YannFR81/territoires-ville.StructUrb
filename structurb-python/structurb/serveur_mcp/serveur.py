"""Serveur MCP de Struct-Urb : fiche du logiciel et liste des outils (le reste est dans le socle commun)."""
from __future__ import annotations

from .. import __version__
from ..signature import DEVISE
from .outils import OUTILS
from .socle import Logiciel, creer_serveur, lancer

LOGICIEL = Logiciel(
    nom="StructUrb",
    version=__version__,
    origine="Struct-Urb 2.1 du CERTU / CEREMA (Visual Basic 6)",
    description="Dimensionnement des structures de chaussées urbaines par le catalogue CERTU : trafic, NE, épaisseurs "
                "pour les qualités de chantier Q1 et Q2, vérification au gel, note de calcul et coupe DXF.",
    instructions=(
        "Choisir la structure avec structures (filtrée par type de voie) et la station météo avec stations, puis "
        "dimensionner. Épaisseurs en cm, indices de gel en °C·j. exporter écrit la note HTML (à imprimer en PDF), "
        "la coupe DXF, la note Markdown, le JSON ou le fichier d’étude .urb ; ouvrir_etude et calculer_etude lisent "
        "un .urb. Les chemins sont absolus ; aucun fichier n’est remplacé sans ecraser=True. Les résultats sont à "
        "vérifier par le projeteur."),
    depot="https://github.com/YannFR81/territoires-ville.StructUrb",
    complements={"devise": DEVISE},
)


def serveur():
    return creer_serveur(LOGICIEL, OUTILS)


def main() -> None:
    lancer(LOGICIEL, OUTILS)
