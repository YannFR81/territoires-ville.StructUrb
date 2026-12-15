"""Tests du serveur MCP : outils appelés en direct (sans client MCP), puis démarrage réel en stdio si ``mcp`` est installé."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from structurb.serveur_mcp import (
    FORMATS_EXPORT,
    OUTILS,
    ErreurOutil,
    outil_aide,
    outil_calculer_etude,
    outil_dimensionner,
    outil_exporter,
    outil_lister_stations,
    outil_lister_structures,
    outil_ouvrir_etude,
)
from structurb.urb import EtudeUrb, ecrire_urb

RACINE = Path(__file__).resolve().parents[2]

# Cas de la notice (README) : Pavés/GNT, desserte, 12 PL/j, 2 %, 20 ans, PF2, Toulouse, agglo moyenne, pente 0,5.
PARAMS = {
    "structure": "Pavés/GNT",
    "type_voie": "desserte",
    "trafic_initial_pl": 12,
    "croissance_pct": 2,
    "duree_ans": 20,
    "plate_forme": "PF2",
    "station": "Toulouse",
    "taille_agglo": "moyenne",
    "pente_sol_pourcent": 0.5,
    "titre": "Rue des Lilas",
}


@pytest.fixture(autouse=True)
def _catalogue(monkeypatch):
    monkeypatch.setenv("STRUCTURB_CATALOGUE", str(RACINE))


def test_lister_structures_filtre_par_voie():
    r = outil_lister_structures("desserte")
    abreges = {s["abrege"] for s in r["structures"]}
    assert "Pavés/GNT" in abreges
    assert all("desserte" in s["voies"] for s in r["structures"])
    assert len(outil_lister_structures()["structures"]) == 69


def test_lister_structures_voie_inconnue():
    with pytest.raises(ErreurOutil, match="Type de voie inconnu"):
        outil_lister_structures("autoroute")


def test_lister_stations():
    r = outil_lister_stations()
    assert len(r["stations"]) == 84
    assert any(s["nom"] == "Toulouse" for s in r["stations"])


def test_aide():
    liste = outil_aide()
    assert liste["rubriques_certu"] and liste["documentation"]
    sujet = liste["rubriques_certu"][0]["sujet"]
    assert outil_aide(sujet)["texte"]
    with pytest.raises(ErreurOutil, match="Rubrique d’aide inconnue"):
        outil_aide("inexistante")


def test_dimensionner_rend_le_json_de_la_note():
    r = outil_dimensionner(PARAMS)
    d = r["donnees"]
    assert d["format"] == "structurb-note/1"
    assert d["structure"]["abrege"].strip() == "Pavés/GNT"
    assert d["resultats"]["q1"]["trouvee"]
    assert d["resultats"]["gel"]["indice_reference"] is not None
    assert "Pavés/GNT" in r["resume"]
    json.dumps(r, ensure_ascii=False)  # sérialisable tel quel


def test_dimensionner_accepte_une_chaine_json():
    assert outil_dimensionner(json.dumps(PARAMS))["donnees"] == outil_dimensionner(PARAMS)["donnees"]


def test_dimensionner_cam_impose():
    base = outil_dimensionner(PARAMS)["donnees"]["resultats"]
    impose = outil_dimensionner({**PARAMS, "cam": 0.5})["donnees"]["resultats"]
    assert impose["cam"] == 0.5
    assert impose["ne_equivalent"] != base["ne_equivalent"]
    with pytest.raises(ErreurOutil, match="CAM"):
        outil_dimensionner({**PARAMS, "cam": 0})


@pytest.mark.parametrize(
    "modif, message",
    [
        ({"type_voie": None}, "Type de voie obligatoire"),
        ({"plate_forme": "PF9"}, "Classe de plate-forme"),
        ({"structure": "Inconnue"}, "Structure inconnue"),
        ({"station": "Atlantide"}, "Station météo inconnue"),
        ({"trafic_initial_pl": "beaucoup"}, "nombre entier attendu"),
    ],
)
def test_dimensionner_erreurs_en_francais(modif, message):
    with pytest.raises(ErreurOutil, match=message):
        outil_dimensionner({**PARAMS, **modif})


def test_dimensionner_parametres_non_objet():
    with pytest.raises(ErreurOutil, match="objet JSON attendu"):
        outil_dimensionner([1, 2])
    with pytest.raises(ErreurOutil, match="JSON invalide"):
        outil_dimensionner("{pas du json")


@pytest.mark.parametrize("fmt, ext, debut", [
    ("html", ".html", "<!doctype html"),
    ("dxf", ".dxf", "0\nSECTION"),
    ("markdown", ".md", "# Note de calcul Struct-Urb"),
    ("json", ".json", "{"),
    ("urb", ".urb", '"Fichier Struct-Urb 2.0"'),
])
def test_exporter_chaque_format(tmp_path, fmt, ext, debut):
    sortie = tmp_path / f"etude{ext}"
    r = outil_exporter(PARAMS, fmt, str(sortie))
    assert r["chemin"] == str(sortie) and r["octets"] > 0
    texte = sortie.read_text(encoding="cp1252" if fmt == "urb" else "utf-8")
    assert texte.lower().lstrip().startswith(debut.lower())


def test_formats_documentes():
    assert set(FORMATS_EXPORT) == {"html", "dxf", "markdown", "json", "urb"}


def test_exporter_n_ecrase_pas_sans_parametre(tmp_path):
    sortie = tmp_path / "note.html"
    sortie.write_text("ancien", encoding="utf-8")
    with pytest.raises(ErreurOutil, match="existe déjà"):
        outil_exporter(PARAMS, "html", str(sortie))
    assert sortie.read_text(encoding="utf-8") == "ancien"
    outil_exporter(PARAMS, "html", str(sortie), ecraser=True)
    assert sortie.read_text(encoding="utf-8") != "ancien"


@pytest.mark.parametrize("chemin, message", [
    ("note.html", "Chemin de sortie absolu attendu"),
    ("{tmp}/note.txt", "Extension attendue"),
    ("{tmp}/absent/note.html", "Dossier de sortie introuvable"),
])
def test_exporter_chemins_refuses(tmp_path, chemin, message):
    with pytest.raises(ErreurOutil, match=message):
        outil_exporter(PARAMS, "html", chemin.format(tmp=tmp_path))


def test_exporter_format_inconnu(tmp_path):
    with pytest.raises(ErreurOutil, match="Format inconnu"):
        outil_exporter(PARAMS, "pdf", str(tmp_path / "note.pdf"))


def test_aller_retour_urb_meme_resultat(tmp_path):
    """Une étude exportée en .urb puis rouverte donne le même dimensionnement."""
    fichier = tmp_path / "lilas.urb"
    outil_exporter(PARAMS, "urb", str(fichier))
    ouverte = outil_ouvrir_etude(str(fichier))
    p = ouverte["parametres"]
    assert p["plate_forme"] == "PF2" and p["station"] == "Toulouse" and p["taille_agglo"] == "moyenne"
    assert p["titre"] == "Rue des Lilas"
    avant = outil_dimensionner(PARAMS)["donnees"]["resultats"]
    apres = outil_calculer_etude(str(fichier))["donnees"]["resultats"]
    assert apres == avant


def test_ouvrir_urb_correspondances_vb6(tmp_path):
    """Indices du VB6 : PF 4 = PF2+, station en base 1, agglo 2 = grande, pente « infinie », a = 0,14 traitée."""
    from structurb.catalogue import ouvrir_fichier_structures
    from structurb.gel import STATIONS_METEO

    cat = ouvrir_fichier_structures(RACINE / "Certu.str")
    i = next(i for i, s in enumerate(cat.structures) if s.abrege.strip() == "Pavés/GNT")
    fichier = tmp_path / "vb6.urb"
    ecrire_urb(fichier, EtudeUrb(
        titre="Essai", type_voie="desserte", qualite="Q2", trafic_initial="25", duree_service=30,
        croissance_pct=1, num_index_structure=cat.structures[i].num_index, cam="0.2", indice_pf=4,
        hiver="HC", indice_station=3, taille_agglo=2, pente_sol="infinie", coef_a=0.14,
        epaisseur_non_gelive=10, indice_gel_perso=150, util_indice_gel_perso=1,
    ))
    r = outil_ouvrir_etude(str(fichier))
    assert r["etude"]["qualite"] == "Q2"
    p = r["parametres"]
    assert p["index"] == i
    assert p["plate_forme"] == "PF2+"
    assert p["station"] == STATIONS_METEO[2].nom
    assert p["taille_agglo"] == "grande"
    assert p["hiver"] == "HC"
    assert "pente_sol_pourcent" not in p
    assert p["couche_forme_traitee"] is True
    assert p["epaisseur_non_gelive_cm"] == 10
    assert p["indice_gel_perso"] == 150
    assert p["cam"] == 0.2 and p["trafic_initial_pl"] == 25


def test_ouvrir_etude_erreurs(tmp_path):
    with pytest.raises(ErreurOutil, match="Chemin absolu attendu"):
        outil_ouvrir_etude("etude.urb")
    with pytest.raises(ErreurOutil, match="Fichier introuvable"):
        outil_ouvrir_etude(str(tmp_path / "absente.urb"))
    faux = tmp_path / "faux.urb"
    faux.write_text("pas une étude\n", encoding="cp1252")
    with pytest.raises(ErreurOutil, match="illisible"):
        outil_ouvrir_etude(str(faux))


def test_descriptions_en_francais_avec_apostrophe_typographique():
    for nom, fonction, description in OUTILS:
        assert "'" not in description, nom
        assert callable(fonction)
    assert {n for n, _, _ in OUTILS} == {
        "lister_structures", "lister_stations", "aide", "dimensionner", "exporter", "ouvrir_etude", "calculer_etude",
    }


# ----------------------------------------------------------------- avec le SDK mcp (Python 3.10+)


def test_serveur_declare_les_outils():
    pytest.importorskip("mcp")
    import asyncio

    from structurb.serveur_mcp import creer_serveur

    outils = asyncio.run(creer_serveur().list_tools())
    noms = {o.name for o in outils}
    assert noms == {n for n, _, _ in OUTILS}
    exporter = next(o for o in outils if o.name == "exporter")
    schema = getattr(exporter, "inputSchema", None) or exporter.input_schema  # SDK 1.x / 2.x
    assert {"parametres", "format", "chemin", "ecraser"} <= set(schema["properties"])
    assert "chemin" in schema["required"]


def test_serveur_stdio_initialise_et_repond(tmp_path):
    """Démarre ``python -m structurb.serveur_mcp`` et dialogue en JSON-RPC sur stdin / stdout."""
    pytest.importorskip("mcp")
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
            "name": "dimensionner", "arguments": {"parametres": PARAMS}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {
            "name": "dimensionner", "arguments": {"parametres": {**PARAMS, "plate_forme": "PF9"}}}},
    ]
    env = {**os.environ, "STRUCTURB_CATALOGUE": str(RACINE), "PYTHONIOENCODING": "utf-8",
           "PYTHONPATH": str(RACINE / "structurb-python")}
    proc = subprocess.Popen(
        [sys.executable, "-m", "structurb.serveur_mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, cwd=str(tmp_path), env=env,
    )
    reponses = {}
    try:
        for m in messages:  # une requête à la fois : le serveur s’arrête dès que stdin est fermé
            proc.stdin.write((json.dumps(m, ensure_ascii=False) + "\n").encode("utf-8"))
            proc.stdin.flush()
            while "id" in m and m["id"] not in reponses:
                ligne = proc.stdout.readline()
                if not ligne:
                    break
                r = json.loads(ligne)
                if "id" in r:
                    reponses[r["id"]] = r
    finally:
        proc.stdin.close()
        try:
            erreurs = proc.communicate(timeout=30)[1]
        except subprocess.TimeoutExpired:
            proc.kill()
            erreurs = proc.communicate()[1]
    assert 1 in reponses, erreurs.decode("utf-8", "replace")
    assert reponses[1]["result"]["serverInfo"]["name"] == "structurb"
    assert len(reponses[2]["result"]["tools"]) == len(OUTILS)
    ok = reponses[3]["result"]
    assert not ok.get("isError")
    assert "Pavés/GNT" in ok["content"][0]["text"]
    ko = reponses[4]["result"]
    assert ko["isError"] and "Classe de plate-forme" in ko["content"][0]["text"]
