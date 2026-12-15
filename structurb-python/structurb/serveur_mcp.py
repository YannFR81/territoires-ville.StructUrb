"""Serveur MCP de Struct-Urb : piloter le moteur de calcul depuis Claude, Antigravity ou un autre client MCP.

Ajout du portage Python (pas d’équivalent dans le VB6). Transport stdio, sans interface graphique :
le moteur (``dimensionner_etude``, ``rapport``, ``dxf``, ``urb``) est appelé directement.

Lancement : ``python -m structurb.serveur_mcp`` (dépendance facultative : ``pip install structurb[mcp]``).

Les fonctions ``outil_*`` sont des fonctions Python ordinaires, testables sans client MCP ;
``creer_serveur`` les déclare comme outils FastMCP. Une erreur de saisie lève ``ErreurOutil``
(message en français), que FastMCP renvoie au client comme résultat d’erreur.

Aucun outil n’écrase un fichier existant sans ``ecraser=True``.
"""

from __future__ import annotations

import functools
import json
import math
import os
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

try:  # pydantic (utilisé par FastMCP) exige typing_extensions.TypedDict avant Python 3.12
    from typing_extensions import TypedDict
except ImportError:  # pragma: no cover - typing_extensions est installé avec mcp
    from typing import TypedDict

from .epaisseur import PLATES_FORMES
from .gel import HIVERS_REFERENCE, STATIONS_METEO
from .page import _AGGLOS, _calculer, _catalogues, _dossier, listes
from .trafic import TYPES_VOIE
from .urb import ENTETE_URB_V2, EtudeUrb, ecrire_urb, formater_note_calcul, lire_urb

NOM_SERVEUR = "structurb"
VARIABLE_CATALOGUE = "STRUCTURB_CATALOGUE"
FORMATS_EXPORT = ("html", "dxf", "markdown", "json", "urb")

# Fichier .urb : indice de plate-forme du VB6 (``ModuleFichier.bas :: DonnerIndicePF``, l. 468 ;
# ``ModuleMain.bas :: MettreAjourOngletPlateForme``) — attention, 3 = PF3 et 4 = PF2+.
_PF_DEPUIS_URB = {1: "PF1", 2: "PF2", 3: "PF3", 4: "PF2+"}
_PF_VERS_URB = {v: k for k, v in _PF_DEPUIS_URB.items()}
# ``ModuleMain.bas`` (OptionANT / OptionAT) : coefficient a = 0,12 pour une couche de forme non traitée.
_COEF_A_NON_TRAITEE = 0.12
_COEF_A_TRAITEE = 0.14


class ErreurOutil(ValueError):
    """Erreur de saisie ou de fichier, renvoyée au client MCP avec un message en français."""


class ParametresEtude(TypedDict, total=False):
    """Paramètres d’un dimensionnement (mêmes clés que l’outil ``dimensionner_chaussee`` de la page)."""

    index: int
    structure: str
    type_voie: str
    trafic_initial_pl: int
    croissance_pct: int
    duree_ans: int
    plate_forme: str
    cam: float
    station: str
    hiver: str
    taille_agglo: str
    indice_gel_perso: int
    pente_sol_pourcent: float
    epaisseur_non_gelive_cm: float
    couche_forme_traitee: bool
    norme_2019: bool
    fidele_vb6: bool
    titre: str
    variante: str
    date: str
    unite_dxf: str


_DESCRIPTION_PARAMETRES = (
    "Paramètres (objet JSON) : type_voie (" + ", ".join(TYPES_VOIE) + ") ; structure (abrégé, ex. « Pavés/GNT ») "
    "ou index (voir lister_structures) ; trafic_initial_pl (PL/j) ; plate_forme (" + ", ".join(PLATES_FORMES) + ") ; "
    "facultatifs : croissance_pct (0 à 5), duree_ans, cam (sinon CAM préconisé), station (voir lister_stations), "
    "hiver (" + ", ".join(HIVERS_REFERENCE) + "), taille_agglo (" + ", ".join(_AGGLOS) + "), indice_gel_perso, "
    "pente_sol_pourcent, epaisseur_non_gelive_cm, couche_forme_traitee, norme_2019 (Kcr 0,7), fidele_vb6, "
    "titre, variante, date, unite_dxf (m, cm, mm)."
)


# --------------------------------------------------------------------------- outils


def _dossier_catalogue(dossier_catalogue: Optional[Union[str, Path]] = None) -> Path:
    """Dossier de ``Certu.str`` / ``Certu.mts`` : argument, puis variable ``STRUCTURB_CATALOGUE``, puis recherche."""
    d = dossier_catalogue or os.environ.get(VARIABLE_CATALOGUE) or None
    try:
        chemin = _dossier(d)
    except ValueError:
        raise ErreurOutil(
            f"Catalogues Certu.str et Certu.mts introuvables : définir la variable {VARIABLE_CATALOGUE} "
            "avec le dossier qui les contient."
        ) from None
    if not ((chemin / "Certu.str").is_file() and (chemin / "Certu.mts").is_file()):
        raise ErreurOutil(f"Certu.str et Certu.mts absents du dossier {chemin}.")
    return chemin


def outil_lister_structures(type_voie: Optional[str] = None, dossier_catalogue: Optional[str] = None) -> dict:
    """Structures du catalogue CERTU, éventuellement limitées à celles prévues pour un type de voie."""
    if type_voie is not None and type_voie not in TYPES_VOIE:
        raise ErreurOutil(f"Type de voie inconnu : {type_voie!r} (attendu : {', '.join(TYPES_VOIE)}).")
    l = listes(_dossier_catalogue(dossier_catalogue))
    structures = [
        {**s, "abrege": s["abrege"].strip()}
        for s in l["structures"]
        if type_voie is None or type_voie in s["voies"]
    ]
    return {"type_voie": type_voie, "voies": l["voies"], "structures": structures}


def outil_lister_stations() -> dict:
    """Stations météo du logiciel et leurs indices de gel (°C·j) pour les trois hivers de référence."""
    return {
        "hivers": list(HIVERS_REFERENCE),
        "stations": [
            {"nom": s.nom, "departement": s.departement, "altitude": s.altitude,
             "HE": s.hre, "HRNE": s.hrne, "HC": s.hc}
            for s in STATIONS_METEO
        ],
    }


def outil_aide(sujet: Optional[str] = None, dossier_catalogue: Optional[str] = None) -> dict:
    """Aide du logiciel d’origine (CERTU) et documentation du portage ; sans sujet, liste des rubriques."""
    from .aide import DOCUMENTATION, SUJETS_CERTU, aide_certu, html_vers_texte

    if not sujet:
        return {
            "rubriques_certu": [{"sujet": s, "titre": t} for s, (_, t) in SUJETS_CERTU.items()],
            "documentation": [{"sujet": d["id"], "titre": d["titre"]} for d in DOCUMENTATION],
        }
    if sujet in SUJETS_CERTU:
        r = aide_certu(_dossier_catalogue(dossier_catalogue))[sujet]
        return {"sujet": sujet, "titre": r["titre"], "texte": r["texte"]}
    for d in DOCUMENTATION:
        if d["id"] == sujet:
            return {"sujet": sujet, "titre": d["titre"], "texte": html_vers_texte(d["html"])}
    raise ErreurOutil(f"Rubrique d’aide inconnue : {sujet!r} (appeler aide sans sujet pour la liste).")


def _verifier_parametres(parametres: Any) -> dict:
    if isinstance(parametres, str):
        try:
            parametres = json.loads(parametres)
        except json.JSONDecodeError as e:
            raise ErreurOutil(f"Paramètres : JSON invalide ({e}).") from None
    if not isinstance(parametres, dict):
        raise ErreurOutil("Paramètres : objet JSON attendu.")
    return dict(parametres)


def _calcul_complet(parametres: Any, dossier_catalogue: Optional[str]) -> dict:
    """Calcul par le même point d’entrée que la page autonome (validation des saisies comprise)."""
    p = _verifier_parametres(parametres)
    dossier = _dossier_catalogue(dossier_catalogue)
    try:
        return _calculer(p, dossier)
    except (ValueError, KeyError) as e:
        raise ErreurOutil(str(e.args[0] if e.args else e)) from None


def outil_dimensionner(parametres: ParametresEtude, dossier_catalogue: Optional[str] = None) -> dict:
    """Dimensionnement complet : trafic, NE, épaisseurs Q1 / Q2 et vérification au gel, en JSON."""
    r = _calcul_complet(parametres, dossier_catalogue)
    return {"donnees": r["donnees"], "resume": r["resume"]}


def _chemin_sortie(chemin: str, ecraser: bool, extension: str) -> Path:
    if not chemin:
        raise ErreurOutil("Chemin de sortie obligatoire.")
    c = Path(chemin)
    if not c.is_absolute():
        raise ErreurOutil(f"Chemin de sortie absolu attendu (reçu : {chemin!r}).")
    if c.suffix.lower() != extension:
        raise ErreurOutil(f"Extension attendue pour ce format : {extension} (reçu : {c.name!r}).")
    if not c.parent.is_dir():
        raise ErreurOutil(f"Dossier de sortie introuvable : {c.parent}.")
    if c.is_dir():
        raise ErreurOutil(f"Le chemin de sortie est un dossier : {c}.")
    if c.exists() and not ecraser:
        raise ErreurOutil(f"Le fichier {c} existe déjà : passer ecraser=true pour le remplacer.")
    return c


_EXTENSIONS = {"html": ".html", "dxf": ".dxf", "markdown": ".md", "json": ".json", "urb": ".urb"}


def outil_exporter(
    parametres: ParametresEtude,
    format: str,
    chemin: str,
    ecraser: bool = False,
    dossier_catalogue: Optional[str] = None,
) -> dict:
    """Calcule l’étude puis écrit la note HTML, la coupe DXF, la note Markdown, le JSON ou le fichier .urb."""
    if format not in FORMATS_EXPORT:
        raise ErreurOutil(f"Format inconnu : {format!r} (attendu : {', '.join(FORMATS_EXPORT)}).")
    sortie = _chemin_sortie(chemin, ecraser, _EXTENSIONS[format])
    p = _verifier_parametres(parametres)
    r = _calcul_complet(p, dossier_catalogue)
    if format == "html":
        sortie.write_text(r["html"], encoding="utf-8")
    elif format == "dxf":
        if r["dxf"] is None:
            raise ErreurOutil("Pas de coupe à dessiner : épaisseurs non trouvées pour cette étude.")
        sortie.write_text(r["dxf"], encoding="utf-8")
    elif format == "json":
        sortie.write_text(json.dumps(r["donnees"], ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        etude = etude_urb_depuis_parametres(r["donnees"], p, dossier_catalogue)
        if format == "urb":
            ecrire_urb(sortie, etude)
        else:
            sortie.write_text(_note_markdown(etude, r["donnees"], p, dossier_catalogue), encoding="utf-8")
    return {"format": format, "chemin": str(sortie), "octets": sortie.stat().st_size, "resume": r["resume"]}


def _note_markdown(etude: EtudeUrb, donnees: dict, p: dict, dossier_catalogue: Optional[str]) -> str:
    from .etude import dimensionner_etude

    cat, mts = _catalogues(str(_dossier_catalogue(dossier_catalogue)))
    e = donnees["entrees"]
    s = cat.structures[e["index"]]
    params = {k: v for k, v in e.items() if k != "index"}
    res = dimensionner_etude(cat, mts, s, **params)
    return formater_note_calcul(etude, res, s)


# --------------------------------------------------------------------------- fichiers .urb


def _nombre_urb(texte: str) -> Optional[float]:
    try:
        x = float(str(texte).strip().replace(",", "."))
    except ValueError:
        return None
    return x if math.isfinite(x) else None


def parametres_depuis_urb(etude: EtudeUrb, dossier_catalogue: Optional[str] = None) -> Dict[str, Any]:
    """Paramètres de calcul tirés d’une étude ``.urb`` (correspondances de ``frmDocument.frm`` l. 2686-2751).

    - structure : recherche par ``num_index`` dans ``Certu.str`` (``ModuleFichier.bas :: OuvrirEtude``),
      en privilégiant les structures prévues pour le type de voie ;
    - plate-forme : 1 = PF1, 2 = PF2, 3 = PF3, 4 = PF2+ (``DonnerIndicePF``) ;
    - station : position dans la liste (base 1) ; taille d’agglomération : 0, 1, 2 = petite, moyenne, grande ;
    - pente non numérique (« infinie ») : sol non gélif, pente absente ;
    - coefficient a = 0,12 : couche de forme non traitée, sinon traitée.
    """
    from .etude import structures_compatibles

    if etude.util_fichier_perso:
        raise ErreurOutil(
            f"Étude faite avec un catalogue de structures personnel ({etude.fichier_perso!r}) : non pris en charge."
        )
    cat, _ = _catalogues(str(_dossier_catalogue(dossier_catalogue)))
    candidats = [i for i, s in enumerate(cat.structures) if s.num_index == etude.num_index_structure]
    if not candidats:
        raise ErreurOutil(
            f"Structure n° {etude.num_index_structure} absente de Certu.str (étude Struct-Urb version 1 ?)."
        )
    compatibles = {i for i, _ in structures_compatibles(cat, etude.type_voie)}
    index = next((i for i in candidats if i in compatibles), candidats[0])

    p: Dict[str, Any] = {
        "index": index,
        "type_voie": etude.type_voie,
        "croissance_pct": int(etude.croissance_pct),
        "duree_ans": int(etude.duree_service),
        "plate_forme": _PF_DEPUIS_URB.get(int(etude.indice_pf)),
        "hiver": etude.hiver,
        "taille_agglo": _AGGLOS[etude.taille_agglo] if 0 <= etude.taille_agglo <= 2 else None,
        "epaisseur_non_gelive_cm": float(etude.epaisseur_non_gelive),
        "couche_forme_traitee": abs(float(etude.coef_a) - _COEF_A_NON_TRAITEE) > 1e-6,
        "titre": etude.titre,
        "variante": etude.variante,
        "date": etude.date,
    }
    trafic = _nombre_urb(etude.trafic_initial)
    if trafic is not None:
        p["trafic_initial_pl"] = int(trafic)
    cam = _nombre_urb(etude.cam)
    if cam is not None and cam > 0:
        p["cam"] = cam
    if 1 <= etude.indice_station <= len(STATIONS_METEO):
        p["station"] = STATIONS_METEO[etude.indice_station - 1].nom
    pente = _nombre_urb(etude.pente_sol)
    if pente is not None:
        p["pente_sol_pourcent"] = pente
    if etude.util_indice_gel_perso:
        p["indice_gel_perso"] = int(etude.indice_gel_perso)
    return {k: v for k, v in p.items() if v is not None}


def etude_urb_depuis_parametres(donnees: dict, p: dict, dossier_catalogue: Optional[str] = None) -> EtudeUrb:
    """Étude ``.urb`` correspondant à un calcul (``ModuleFichier.bas :: EcrireDansFichier``)."""
    cat, _ = _catalogues(str(_dossier_catalogue(dossier_catalogue)))
    e = donnees["entrees"]
    s = cat.structures[e["index"]]
    station = e.get("station")
    ind_station = next((i + 1 for i, st in enumerate(STATIONS_METEO) if st.nom == station), 1)
    pente = e.get("pente_sol_pourcent")
    indice_perso = e.get("indice_gel_perso")
    return EtudeUrb(
        entete=ENTETE_URB_V2,
        titre=str(p.get("titre") or ""),
        type_voie=e["type_voie"],
        qualite="Q1",
        variante=str(p.get("variante") or ""),
        date=str(p.get("date") or ""),
        trafic_initial=str(e["trafic_initial_pl"]),
        duree_service=int(e["duree_ans"]),
        croissance_pct=int(e["croissance_pct"]),
        trafic_cumule=str(donnees["resultats"]["trafic_cumule"]),
        num_index_structure=s.num_index,
        cam=f"{donnees['resultats']['cam']:g}",
        indice_pf=_PF_VERS_URB[e["plate_forme"]],
        hiver=e.get("hiver") or "HRNE",
        indice_station=ind_station,
        taille_agglo=_AGGLOS.index(e.get("taille_agglo") or "petite"),
        type_gel_sol=2,
        pente_sol="infinie" if pente is None else f"{pente:g}",
        coef_a=_COEF_A_TRAITEE if e.get("couche_forme_traitee") else _COEF_A_NON_TRAITEE,
        epaisseur_non_gelive=int(round(e.get("epaisseur_non_gelive_cm") or 0)),
        indice_gel_perso=int(indice_perso or 0),
        util_indice_gel_perso=1 if indice_perso is not None else 0,
    )


def outil_ouvrir_etude(chemin: str, dossier_catalogue: Optional[str] = None) -> dict:
    """Lit un fichier d’étude ``.urb`` (Struct-Urb 1.0 ou 2.0) : contenu brut et paramètres de calcul."""
    c = Path(chemin)
    if not c.is_absolute():
        raise ErreurOutil(f"Chemin absolu attendu (reçu : {chemin!r}).")
    try:
        etude = lire_urb(c)
    except FileNotFoundError:
        raise ErreurOutil(f"Fichier introuvable : {c}.") from None
    except (ValueError, IndexError, UnicodeDecodeError) as e:
        raise ErreurOutil(f"Fichier .urb illisible ({c.name}) : {e}") from None
    return {
        "chemin": str(c),
        "etude": asdict(etude),
        "parametres": parametres_depuis_urb(etude, dossier_catalogue),
        "remarque": (
            "Les « parametres » se passent tels quels à dimensionner ou exporter. La qualité de chantier "
            f"enregistrée ({etude.qualite}) ne change pas le calcul : Q1 et Q2 sont toujours rendues."
        ),
    }


def outil_calculer_etude(chemin: str, dossier_catalogue: Optional[str] = None) -> dict:
    """Ouvre un fichier ``.urb`` et le dimensionne (raccourci de ouvrir_etude puis dimensionner)."""
    ouverte = outil_ouvrir_etude(chemin, dossier_catalogue)
    r = outil_dimensionner(ouverte["parametres"], dossier_catalogue)
    return {"chemin": ouverte["chemin"], "parametres": ouverte["parametres"], **r}


# --------------------------------------------------------------------------- serveur MCP

OUTILS: List[tuple] = [
    ("lister_structures", outil_lister_structures,
     "Liste les structures de chaussée du catalogue CERTU (Certu.str) : index, abrégé, famille, plage de NE "
     "et types de voie prévus. Filtre facultatif type_voie (" + ", ".join(TYPES_VOIE) + ")."),
    ("lister_stations", outil_lister_stations,
     "Liste les 84 stations météo de Struct-Urb et leurs indices de gel de référence (°C·j) "
     "pour les hivers HE, HRNE et HC."),
    ("aide", outil_aide,
     "Aide en ligne : rubriques du logiciel d’origine (CERTU) et documentation du portage. "
     "Sans sujet : liste des rubriques."),
    ("dimensionner", outil_dimensionner,
     "Dimensionne une structure de chaussée urbaine avec le catalogue CERTU : trafic cumulé, CAM, NE, "
     "épaisseurs pour les qualités de chantier Q1 et Q2, vérification au gel si une station (ou un indice "
     "personnel) et la pente du sol sont fournies. Rend le JSON « structurb-note/1 » et un résumé. "
     + _DESCRIPTION_PARAMETRES),
    ("exporter", outil_exporter,
     "Calcule l’étude et l’écrit dans un fichier : format html (note de calcul A4), dxf (coupe annotée R12), "
     "markdown (note .md), json (données) ou urb (fichier d’étude Struct-Urb). chemin : chemin absolu avec "
     "l’extension du format (.html, .dxf, .md, .json, .urb) ; un fichier existant n’est remplacé qu’avec "
     "ecraser=true. Paramètres : mêmes clés que dimensionner."),
    ("ouvrir_etude", outil_ouvrir_etude,
     "Ouvre un fichier d’étude Struct-Urb (.urb, chemin absolu) : rend son contenu et les paramètres "
     "de calcul correspondants, à passer à dimensionner ou exporter."),
    ("calculer_etude", outil_calculer_etude,
     "Ouvre un fichier d’étude .urb (chemin absolu) et rend directement le dimensionnement en JSON."),
]


def _message_lisible(fonction, ToolError):
    """Transmet le message français d’``ErreurOutil`` au client (le SDK masque le texte des autres exceptions)."""

    @functools.wraps(fonction)
    def outil(*args, **kwargs):
        try:
            return fonction(*args, **kwargs)
        except ErreurOutil as e:
            raise ToolError(str(e)) from e

    return outil


def creer_serveur():
    """Serveur MCP (FastMCP, ou MCPServer du SDK 2.x) avec les outils de Struct-Urb (exige le paquet ``mcp``)."""
    try:  # SDK mcp 2.x : FastMCP s’appelle MCPServer
        from mcp.server.mcpserver import MCPServer as Serveur
        from mcp.server.mcpserver.exceptions import ToolError
    except ImportError:
        try:  # SDK mcp 1.x
            from mcp.server.fastmcp import FastMCP as Serveur
            from mcp.server.fastmcp.exceptions import ToolError
        except ImportError as e:  # pragma: no cover - dépend de l’installation
            raise SystemExit(
                "Le paquet « mcp » n’est pas installé : pip install \"structurb[mcp]\" (Python 3.10 ou plus)."
            ) from e
    from mcp.types import ToolAnnotations

    serveur = Serveur(
        NOM_SERVEUR,
        instructions=(
            "Struct-Urb : dimensionnement des structures de chaussées urbaines par le catalogue CERTU / Cerema "
            "(portage Python non officiel). Commencer par lister_structures pour choisir une structure, "
            "puis dimensionner ; exporter écrit la note ou la coupe. Résultats à vérifier par le projeteur."
        ),
    )
    for nom, fonction, description in OUTILS:
        ecrit = nom == "exporter"
        serveur.add_tool(
            _message_lisible(fonction, ToolError),
            name=nom,
            description=description,
            annotations=ToolAnnotations(readOnlyHint=not ecrit, destructiveHint=ecrit, idempotentHint=True),
        )
    return serveur


def main() -> None:
    """Point d’entrée : serveur MCP en transport stdio."""
    creer_serveur().run("stdio")


if __name__ == "__main__":
    main()
