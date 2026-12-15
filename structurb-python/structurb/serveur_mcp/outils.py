"""Outils MCP de Struct-Urb : fonctions Python pures (sans ``mcp``), testables seules, qui rendent des dictionnaires.

Le calcul passe par ``page._calculer``, le même point d'entrée que la page autonome (validation des saisies
comprise). Épaisseurs en centimètres, indices de gel en °C·j.
"""
from __future__ import annotations

import json
import math
import os
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from ..epaisseur import PLATES_FORMES
from ..gel import COEF_A_NON_TRAITEE, COEF_A_TRAITEE, HIVERS_REFERENCE, STATIONS_METEO
from ..page import _AGGLOS, _calculer, _catalogues, _dossier, listes
from ..trafic import TYPES_VOIE
from ..urb import ENTETE_URB_V2, EtudeUrb, ecrire_urb, formater_note_calcul, lire_urb
from .socle import ErreurOutil, chemin_entree, fichiers_sortie
from .socle import dossier_sortie as _dossier_sortie

VARIABLE_CATALOGUE = "STRUCTURB_CATALOGUE"
FORMATS = ("html", "dxf", "md", "json", "urb")
FORMATS_PAR_DEFAUT = ("html", "dxf")

# Fichier .urb : indice de plate-forme du VB6 (``ModuleFichier.bas :: DonnerIndicePF``, l. 468 ;
# ``ModuleMain.bas :: MettreAjourOngletPlateForme``) — attention, 3 = PF3 et 4 = PF2+.
_PF_DEPUIS_URB = {1: "PF1", 2: "PF2", 3: "PF3", 4: "PF2+"}
_PF_VERS_URB = {v: k for k, v in _PF_DEPUIS_URB.items()}
# Pente « Infinie » du VB6 (``MsgUtilisateur.bas :: MsgInfinie``) : sol très gélif, Qg = 0 (``CalculerQg``).
# Dans les paramètres JSON, elle s'écrit "infinie" (JSON n'a pas d'infini) ; le moteur reçoit ``math.inf``.
PENTE_INFINIE = "infinie"
_MSG_INFINIE_VB6 = "Infinie"


# ---------------------------------------------------------------------------------------------------- catalogue
def _dossier_catalogue() -> Path:
    """Dossier de ``Certu.str`` / ``Certu.mts`` : variable ``STRUCTURB_CATALOGUE``, sinon dossier courant ou dépôt."""
    try:
        d = _dossier(os.environ.get(VARIABLE_CATALOGUE) or None)
    except ValueError:
        raise ErreurOutil(f"Catalogues Certu.str et Certu.mts introuvables : définissez la variable "
                          f"{VARIABLE_CATALOGUE} avec le dossier qui les contient.") from None
    if not ((d / "Certu.str").is_file() and (d / "Certu.mts").is_file()):
        raise ErreurOutil(f"Certu.str et Certu.mts absents du dossier « {d} ».")
    return d


def structures(type_voie: str = "") -> dict:
    """Structures de chaussée du catalogue CERTU (Certu.str) : index, abrégé, famille, plage de NE et types de voie
    prévus. ``type_voie`` (desserte, distribution, principale, bus, parking, giratoire_distribution,
    giratoire_principale…) ne garde que les structures prévues pour ce type ; vide = toutes."""
    if type_voie and type_voie not in TYPES_VOIE:
        raise ErreurOutil(f"Type de voie inconnu : « {type_voie} » (attendu : {', '.join(TYPES_VOIE)}).")
    l = listes(_dossier_catalogue())
    retenues = [{**s, "abrege": s["abrege"].strip()} for s in l["structures"]
                if not type_voie or type_voie in s["voies"]]
    return {"type_voie": type_voie or None, "voies": l["voies"], "nombre": len(retenues), "structures": retenues}


def stations(recherche: str = "") -> dict:
    """Stations météo de Struct-Urb (84) : département, altitude et indices de gel de référence (°C·j) des hivers HE,
    HRNE et HC. ``recherche`` : début du nom ou numéro de département (ex. « Toul », « 81 ») ; vide = toutes."""
    r = (recherche or "").strip().lower()
    retenues = [s for s in STATIONS_METEO
                if not r or s.nom.lower().startswith(r) or s.departement.lower() == r]
    return {"hivers": list(HIVERS_REFERENCE), "nombre": len(retenues),
            "stations": [{"nom": s.nom, "departement": s.departement, "altitude": s.altitude,
                          "HE": s.hre, "HRNE": s.hrne, "HC": s.hc} for s in retenues]}


def aide(sujet: str = "") -> dict:
    """Aide en ligne : rubriques du logiciel d'origine (CERTU) et documentation du portage (fonctionnement du calcul,
    place de la norme NF P98-086, limites). Sans ``sujet`` : liste des rubriques."""
    from ..aide import DOCUMENTATION, SUJETS_CERTU, aide_certu, html_vers_texte

    if not sujet:
        return {"rubriques_certu": [{"sujet": s, "titre": t} for s, (_, t) in SUJETS_CERTU.items()],
                "documentation": [{"sujet": d["id"], "titre": d["titre"]} for d in DOCUMENTATION]}
    if sujet in SUJETS_CERTU:
        r = aide_certu(_dossier_catalogue())[sujet]
        return {"sujet": sujet, "titre": r["titre"], "texte": r["texte"]}
    for d in DOCUMENTATION:
        if d["id"] == sujet:
            return {"sujet": sujet, "titre": d["titre"], "texte": html_vers_texte(d["html"])}
    raise ErreurOutil(f"Rubrique d’aide inconnue : « {sujet} » (appelez aide sans sujet pour la liste).")


# ---------------------------------------------------------------------------------------------------- calcul
def _parametres(parametres: Any) -> dict:
    if isinstance(parametres, str):
        try:
            parametres = json.loads(parametres)
        except json.JSONDecodeError as e:
            raise ErreurOutil(f"Paramètres : JSON invalide ({e}).") from None
    if not isinstance(parametres, dict):
        raise ErreurOutil("Paramètres : objet JSON attendu.")
    return dict(parametres)


def _pente_infinie(v: Any) -> bool:
    return (isinstance(v, str) and v.strip().lower() in (PENTE_INFINIE, "inf", "infini")) or \
        (isinstance(v, float) and math.isinf(v) and v > 0)


def _calcul(p: dict) -> dict:
    infinie = _pente_infinie(p.get("pente_sol_pourcent"))
    if infinie:
        p = {**p, "pente_sol_pourcent": math.inf}
    try:
        r = _calculer(p, _dossier_catalogue())
    except (ValueError, KeyError) as e:
        raise ErreurOutil(str(e.args[0] if e.args else e)) from None
    if infinie:
        r["donnees"]["entrees"]["pente_sol_pourcent"] = PENTE_INFINIE
    return r


def _nb(n) -> str:
    return f"{int(n):,}".replace(",", " ")


def _synthese(r: dict) -> dict:
    """Mesures, alertes et compte rendu d'un calcul (JSON ``structurb-note/1`` dans ``donnees``)."""
    d = r["donnees"]
    res = d["resultats"]
    gel = res["gel"]
    alertes: List[dict] = []
    if res["ne_hors_limite"]:
        alertes.append({"niveau": "grave", "message": f"NE {_nb(res['ne_equivalent'])} hors du domaine de la "
                                                     "structure ou de Struct-Urb."})
    if res["ne_theorique"] is None:
        alertes.append({"niveau": "grave", "message": "Épaisseurs non trouvées : NE hors de la plage de la structure."})
    for q in ("q1", "q2"):
        if res[q] is not None and not res[q]["trouvee"]:
            alertes.append({"niveau": "grave", "message": f"{q.upper()} : épaisseurs non trouvées."})
        if gel.get(q) and not gel[q]["verifiee"]:
            alertes.append({"niveau": "grave", "message": f"{q.upper()} : chaussée NON vérifiée au gel "
                                                         f"(indice admissible {gel[q]['indice_admissible']} °C·j "
                                                         f"< indice de référence {gel['indice_reference']} °C·j)."})
    if res["etude_labo_conseillee"]:
        alertes.append({"niveau": "information", "message": "Étude en laboratoire conseillée."})
    if gel["indice_reference"] is None:
        alertes.append({"niveau": "information", "message": "Gel non vérifié : indiquez une station (ou un indice "
                                                            "personnel) et la pente du sol."})
    return {
        "structure": d["structure"]["abrege"].strip(),
        "mesures": {
            "trafic_cumule_pl": res["trafic_cumule"], "cam": res["cam"], "ne_equivalent": res["ne_equivalent"],
            "ne_theorique": res["ne_theorique"], "indice_gel_reference": gel["indice_reference"],
            "indice_gel_admissible_q1": (gel.get("q1") or {}).get("indice_admissible"),
            "indice_gel_admissible_q2": (gel.get("q2") or {}).get("indice_admissible"),
        },
        "alertes": alertes,
        "rapport": r["resume"],
        "donnees": d,
    }


def dimensionner(parametres: dict) -> dict:
    """Dimensionne une structure de chaussée urbaine avec le catalogue CERTU : trafic cumulé, CAM, NE, épaisseurs des
    couches pour les qualités de chantier Q1 et Q2, vérification au gel si une station (ou un indice personnel) et la
    pente du sol sont fournies. ``parametres`` (objet) : type_voie ; structure (abrégé, ex. « Pavés/GNT ») ou index
    (outil structures) ; trafic_initial_pl (PL/j) ; plate_forme (PF1, PF2, PF2+, PF3) ; facultatifs : croissance_pct
    (0 à 5), duree_ans, cam (sinon CAM préconisé), station (outil stations), hiver (HE, HRNE, HC), taille_agglo
    (petite, moyenne, grande), indice_gel_perso, pente_sol_pourcent (nombre, ou "infinie" pour un sol très
    gélif comme dans le VB6), epaisseur_non_gelive_cm, couche_forme_traitee,
    norme_2019 (méthode simplifiée NF P98-086, Kcr 0,7), fidele_vb6, titre, variante, date, unite_dxf (m, cm, mm).
    Rend mesures, alertes, compte rendu (rapport) et données complètes (JSON « structurb-note/1 »)."""
    return _synthese(_calcul(_parametres(parametres)))


def _ecrire(r: dict, p: dict, dossier: str, nom: str, formats: Optional[List[str]], ecraser: bool) -> List[str]:
    fmts = list(formats) if formats else list(FORMATS_PAR_DEFAUT)
    inconnus = [f for f in fmts if f not in FORMATS]
    if inconnus:
        raise ErreurOutil(f"Format(s) inconnu(s) : {', '.join(inconnus)} (attendu : {', '.join(FORMATS)}).")
    if "dxf" in fmts and r["dxf"] is None:
        raise ErreurOutil("Pas de coupe DXF : épaisseurs non trouvées pour cette étude. Rien n’a été écrit.")
    nom = (nom or "").strip()
    if not nom or re.search(r'[\\/:*?"<>|]', nom):
        raise ErreurOutil(f"Nom de fichier invalide : « {nom} » (sans dossier ni caractère \\ / : * ? \" < > |).")
    d = _dossier_sortie(dossier)
    chemins = fichiers_sortie([d / f"{nom}.{f}" for f in dict.fromkeys(fmts)], ecraser=ecraser)
    etude = None
    for c in chemins:
        f = c.suffix[1:]
        if f == "html":
            c.write_text(r["html"], encoding="utf-8")
        elif f == "dxf":
            c.write_text(r["dxf"], encoding="utf-8")
        elif f == "json":
            c.write_text(json.dumps(r["donnees"], ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            etude = etude or etude_urb_depuis_calcul(r["donnees"], p)
            if f == "urb":
                ecrire_urb(c, etude)
            else:
                c.write_text(_note_markdown(etude, r["donnees"]), encoding="utf-8")
    return [str(c) for c in chemins]


def exporter(parametres: dict, dossier_sortie: str, nom: str = "etude", formats: Optional[List[str]] = None,
             ecraser: bool = False) -> dict:
    """Calcule l'étude (mêmes ``parametres`` que dimensionner) et écrit ``<nom>.<format>`` dans ``dossier_sortie``
    (chemin absolu, créé s'il manque). ``formats`` parmi html (note de calcul A4, à imprimer en PDF), dxf (coupe
    annotée R12, AutoCAD / COVADIS), md (note Markdown), json (données), urb (fichier d'étude Struct-Urb) ; par défaut
    html et dxf. Aucun fichier existant n'est remplacé sans ecraser=True (rien n'est écrit dans ce cas)."""
    p = _parametres(parametres)
    r = _calcul(p)
    return _avec_fichiers(r, _ecrire(r, p, dossier_sortie, nom, formats, ecraser))


def _avec_fichiers(r: dict, fichiers: List[str]) -> dict:
    res = {"fichiers": fichiers, **_synthese(r)}
    if any(f.endswith(".urb") for f in fichiers) and r["donnees"]["entrees"].get("pente_sol_pourcent") is None:
        res["alertes"].append({"niveau": "information", "message": "Pente du sol absente : le fichier .urb reçoit "
                               "« Infinie » (sol très gélif), valeur d’une nouvelle étude dans le VB6."})
    return res


def _note_markdown(etude: EtudeUrb, donnees: dict) -> str:
    from ..etude import dimensionner_etude

    cat, mts = _catalogues(str(_dossier_catalogue()))
    e = donnees["entrees"]
    s = cat.structures[e["index"]]
    params = {k: v for k, v in e.items() if k != "index"}
    if _pente_infinie(params.get("pente_sol_pourcent")):       # "infinie" dans le JSON, math.inf pour le moteur
        params["pente_sol_pourcent"] = math.inf
    res = dimensionner_etude(cat, mts, s, **params)
    return formater_note_calcul(etude, res, s)


# ---------------------------------------------------------------------------------------------------- fichiers .urb
def _nombre_urb(texte: str) -> Optional[float]:
    try:
        x = float(str(texte).strip().replace(",", "."))
    except ValueError:
        return None
    return x if math.isfinite(x) else None


def parametres_depuis_urb(etude: EtudeUrb) -> Dict[str, Any]:
    """Paramètres de calcul tirés d'une étude ``.urb`` (correspondances de ``frmDocument.frm`` l. 2686-2751).

    - structure : recherche par ``num_index`` dans ``Certu.str`` (``ModuleFichier.bas :: OuvrirEtude``),
      en privilégiant les structures prévues pour le type de voie ;
    - plate-forme : 1 = PF1, 2 = PF2, 3 = PF3, 4 = PF2+ (``DonnerIndicePF``) ;
    - station : position dans la liste (base 1, ``ComboStation.ListIndex + 1``) ;
      taille d'agglomération : 0, 1, 2 = petite, moyenne, grande ;
    - pente « Infinie » (``MsgInfinie``) : sol très gélif, Qg = 0 → ``"infinie"`` ;
    - coefficient a = 0,12 : couche de forme non traitée, sinon traitée (``DonnerCoefA``).
    """
    from ..etude import structures_compatibles

    if etude.util_fichier_perso:
        raise ErreurOutil(f"Étude faite avec un catalogue de structures personnel (« {etude.fichier_perso} ») : "
                          "non pris en charge.")
    cat, _ = _catalogues(str(_dossier_catalogue()))
    candidats = [i for i, s in enumerate(cat.structures) if s.num_index == etude.num_index_structure]
    if not candidats:
        raise ErreurOutil(f"Structure n° {etude.num_index_structure} absente de Certu.str "
                          "(étude de Struct-Urb version 1 ?).")
    compatibles = {i for i, _ in structures_compatibles(cat, etude.type_voie)}
    p: Dict[str, Any] = {
        "index": next((i for i in candidats if i in compatibles), candidats[0]),
        "type_voie": etude.type_voie,
        "croissance_pct": int(etude.croissance_pct),
        "duree_ans": int(etude.duree_service),
        "plate_forme": _PF_DEPUIS_URB.get(int(etude.indice_pf)),
        "hiver": etude.hiver,
        "taille_agglo": _AGGLOS[etude.taille_agglo] if 0 <= etude.taille_agglo <= 2 else None,
        "epaisseur_non_gelive_cm": float(etude.epaisseur_non_gelive),
        "couche_forme_traitee": abs(float(etude.coef_a) - COEF_A_NON_TRAITEE) > 1e-6,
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
    if _pente_infinie(etude.pente_sol):
        p["pente_sol_pourcent"] = PENTE_INFINIE
    else:
        pente = _nombre_urb(etude.pente_sol)
        if pente is not None:
            p["pente_sol_pourcent"] = pente
    if etude.util_indice_gel_perso:
        p["indice_gel_perso"] = int(etude.indice_gel_perso)
    return {k: v for k, v in p.items() if v is not None}


def _type_gel_sol(pente: Any) -> int:
    """1 très gélif, 2 peu gélif, 3 non gélif, d'après la pente (``frmDocument.frm :: TextPente_LostFocus``)."""
    if pente is None or _pente_infinie(pente) or float(pente) > 0.4:
        return 1
    return 3 if float(pente) <= 0.05 else 2


def etude_urb_depuis_calcul(donnees: dict, p: dict) -> EtudeUrb:
    """Étude ``.urb`` correspondant à un calcul (``ModuleFichier.bas :: EcrireDansFichier``).

    Sans pente du sol, le fichier reçoit la valeur d'une nouvelle étude du VB6 : « Infinie » (sol très gélif,
    ``frmDocument.frm`` l. 2661-2662), seule valeur non numérique que le VB6 sait relire."""
    cat, _ = _catalogues(str(_dossier_catalogue()))
    e = donnees["entrees"]
    station = e.get("station")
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
        num_index_structure=cat.structures[e["index"]].num_index,
        cam=f"{donnees['resultats']['cam']:g}",
        indice_pf=_PF_VERS_URB[e["plate_forme"]],
        hiver=e.get("hiver") or "HRNE",
        indice_station=next((i + 1 for i, st in enumerate(STATIONS_METEO) if st.nom == station), 1),
        taille_agglo=_AGGLOS.index(e.get("taille_agglo") or "petite"),
        type_gel_sol=_type_gel_sol(pente),
        pente_sol=_MSG_INFINIE_VB6 if pente is None or _pente_infinie(pente) else f"{float(pente):g}",
        coef_a=COEF_A_TRAITEE if e.get("couche_forme_traitee") else COEF_A_NON_TRAITEE,
        epaisseur_non_gelive=int(round(e.get("epaisseur_non_gelive_cm") or 0)),
        indice_gel_perso=int(indice_perso or 0),
        util_indice_gel_perso=1 if indice_perso is not None else 0,
    )


def _lire(chemin: str) -> tuple:
    p = chemin_entree(chemin, [".urb"])
    try:
        return p, lire_urb(p)
    except (ValueError, IndexError, UnicodeDecodeError) as e:
        raise ErreurOutil(f"Fichier d’étude illisible (« {p.name} ») : {e}") from None


def ouvrir_etude(chemin: str) -> dict:
    """Ouvre un fichier d'étude Struct-Urb (.urb, versions 1.0 et 2.0 ; chemin absolu) : contenu du fichier et
    paramètres de calcul correspondants, à passer tels quels à dimensionner ou exporter."""
    p, etude = _lire(chemin)
    return {"chemin": str(p), "etude": asdict(etude), "parametres": parametres_depuis_urb(etude),
            "remarque": f"La qualité de chantier enregistrée ({etude.qualite}) ne change pas le calcul : "
                        "Q1 et Q2 sont toujours rendues."}


def calculer_etude(chemin: str, dossier_sortie: str = "", formats: Optional[List[str]] = None,
                   ecraser: bool = False) -> dict:
    """Ouvre un fichier d'étude .urb (chemin absolu) et le dimensionne : mesures, alertes, compte rendu et données.
    Avec ``dossier_sortie`` (chemin absolu), écrit aussi les fichiers ``formats`` (comme exporter) sous le nom de
    l'étude ; aucun fichier existant n'est remplacé sans ecraser=True."""
    p, etude = _lire(chemin)
    params = parametres_depuis_urb(etude)
    r = _calcul(dict(params))
    fichiers = _ecrire(r, params, dossier_sortie, p.stem, formats, ecraser) if dossier_sortie else []
    return {"chemin": str(p), "parametres": params, **_avec_fichiers(r, fichiers)}


OUTILS = [structures, stations, aide, dimensionner, exporter, ouvrir_etude, calculer_etude]
