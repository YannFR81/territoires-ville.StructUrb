"""Serveur MCP de Struct-Urb : socle commun (copie conforme), outils appelés en direct, puis à travers le SDK mcp."""
import asyncio
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import structurb
from structurb.serveur_mcp import outils
from structurb.serveur_mcp.socle import VERSION_SOCLE, ErreurOutil
from structurb.urb import EtudeUrb, ecrire_urb

# Empreinte SHA-256 de socle.py (fins de ligne LF) pour chaque version du socle commun. Le même dictionnaire est
# recopié dans les tests de chaque logiciel (StructUrb, Girabase…) : une copie retouchée ou en retard échoue ici.
EMPREINTES_SOCLE = {
    "1.0.0": "b1c3fee99179b892b51150f9250e9ac387dc64e21c7a2429f3954f153f057bb0",
}
RACINE = Path(__file__).resolve().parents[2]

# Cas de la notice (README) : Pavés/GNT, desserte, 12 PL/j, 2 %, 20 ans, PF2, Toulouse, agglo moyenne, pente 0,5.
PARAMS = {
    "structure": "Pavés/GNT", "type_voie": "desserte", "trafic_initial_pl": 12, "croissance_pct": 2,
    "duree_ans": 20, "plate_forme": "PF2", "station": "Toulouse", "taille_agglo": "moyenne",
    "pente_sol_pourcent": 0.5, "titre": "Rue des Lilas",
}
NOMS_OUTILS = {"structures", "stations", "aide", "dimensionner", "exporter", "ouvrir_etude", "calculer_etude"}


def test_socle_copie_conforme():
    texte = (Path(outils.__file__).with_name("socle.py")).read_bytes().replace(b"\r\n", b"\n")
    assert VERSION_SOCLE in EMPREINTES_SOCLE, "nouvelle version du socle : ajoutez son empreinte"
    assert hashlib.sha256(texte).hexdigest() == EMPREINTES_SOCLE[VERSION_SOCLE], \
        "socle.py diffère de la référence : ne le modifiez que dans Giration, puis recopiez-le"


@pytest.fixture(autouse=True)
def _catalogue(monkeypatch):
    monkeypatch.setenv("STRUCTURB_CATALOGUE", str(RACINE))


def test_version_egale_a_pyproject():
    texte = (RACINE / "structurb-python" / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'^version = "([^"]+)"', texte, re.M).group(1) == structurb.__version__


def test_outils_nommes_et_decrits_en_francais():
    assert {f.__name__ for f in outils.OUTILS} == NOMS_OUTILS
    for f in outils.OUTILS:
        assert f.__doc__ and len(f.__doc__) > 60, f.__name__


# ---------------------------------------------------------------------------------------------------- en direct
def test_structures():
    tous = outils.structures()
    assert tous["nombre"] == 69
    r = outils.structures("desserte")
    assert "Pavés/GNT" in {s["abrege"] for s in r["structures"]}
    assert all("desserte" in s["voies"] for s in r["structures"]) and r["nombre"] < 69
    with pytest.raises(ErreurOutil, match="Type de voie inconnu"):
        outils.structures("autoroute")


def test_stations():
    assert outils.stations()["nombre"] == 84
    assert [s["nom"] for s in outils.stations("toulo")["stations"]] == ["Toulouse", "Toulon"]
    assert all(s["departement"] == "31" for s in outils.stations("31")["stations"])


def test_aide():
    liste = outils.aide()
    assert liste["rubriques_certu"] and liste["documentation"]
    assert outils.aide(liste["rubriques_certu"][0]["sujet"])["texte"]
    assert outils.aide(liste["documentation"][0]["sujet"])["texte"]
    with pytest.raises(ErreurOutil, match="Rubrique d’aide inconnue"):
        outils.aide("inexistante")


def test_dimensionner():
    r = outils.dimensionner(PARAMS)
    assert r["structure"] == "Pavés/GNT"
    assert r["donnees"]["format"] == "structurb-note/1" and r["donnees"]["resultats"]["q1"]["trouvee"]
    m = r["mesures"]
    assert m["trafic_cumule_pl"] == r["donnees"]["resultats"]["trafic_cumule"] and m["ne_equivalent"] > 0
    assert m["indice_gel_reference"] is not None
    assert "Pavés/GNT" in r["rapport"] and isinstance(r["alertes"], list)
    json.dumps(r, ensure_ascii=False)
    assert outils.dimensionner(json.dumps(PARAMS))["donnees"] == r["donnees"]     # chaîne JSON acceptée


def test_dimensionner_alerte_sans_gel():
    p = {k: v for k, v in PARAMS.items() if k not in ("station", "pente_sol_pourcent")}
    r = outils.dimensionner(p)
    assert r["mesures"]["indice_gel_reference"] is None
    assert any("Gel non vérifié" in a["message"] for a in r["alertes"])


def test_dimensionner_cam_impose():
    base = outils.dimensionner(PARAMS)["mesures"]
    impose = outils.dimensionner({**PARAMS, "cam": 0.5})["mesures"]
    assert impose["cam"] == 0.5 and impose["ne_equivalent"] != base["ne_equivalent"]
    with pytest.raises(ErreurOutil, match="CAM"):
        outils.dimensionner({**PARAMS, "cam": 0})


@pytest.mark.parametrize("modif, message", [
    ({"type_voie": None}, "Type de voie obligatoire"),
    ({"plate_forme": "PF9"}, "Classe de plate-forme"),
    ({"structure": "Inconnue"}, "Structure inconnue"),
    ({"station": "Atlantide"}, "Station météo inconnue"),
    ({"trafic_initial_pl": "beaucoup"}, "nombre entier attendu"),
])
def test_dimensionner_erreurs_en_francais(modif, message):
    with pytest.raises(ErreurOutil, match=message):
        outils.dimensionner({**PARAMS, **modif})


def test_dimensionner_parametres_illisibles():
    with pytest.raises(ErreurOutil, match="objet JSON attendu"):
        outils.dimensionner([1, 2])
    with pytest.raises(ErreurOutil, match="JSON invalide"):
        outils.dimensionner("{pas du json")


def test_exporter_tous_les_formats(tmp_path):
    sortie = tmp_path / "sortie"                       # créé s'il manque
    r = outils.exporter(PARAMS, str(sortie), nom="lilas", formats=list(outils.FORMATS))
    assert sorted(Path(f).name for f in r["fichiers"]) == sorted(f"lilas.{f}" for f in outils.FORMATS)
    debuts = {"html": "<!doctype html", "dxf": "0\nsection", "md": "# note de calcul struct-urb", "json": "{",
              "urb": '"fichier struct-urb 2.0"'}
    for f in r["fichiers"]:
        p = Path(f)
        texte = p.read_text(encoding="cp1252" if p.suffix == ".urb" else "utf-8")
        assert texte.lstrip().lower().startswith(debuts[p.suffix[1:]]), p.name
    assert r["mesures"]["ne_equivalent"] > 0


def test_exporter_par_defaut_html_et_dxf(tmp_path):
    r = outils.exporter(PARAMS, str(tmp_path))
    assert sorted(Path(f).name for f in r["fichiers"]) == ["etude.dxf", "etude.html"]


def test_exporter_n_ecrase_pas_sans_parametre(tmp_path):
    (tmp_path / "etude.html").write_text("ancien", encoding="utf-8")
    with pytest.raises(ErreurOutil, match="ecraser=True"):
        outils.exporter(PARAMS, str(tmp_path))
    assert (tmp_path / "etude.html").read_text(encoding="utf-8") == "ancien"
    assert not (tmp_path / "etude.dxf").exists()        # rien n’a été écrit
    outils.exporter(PARAMS, str(tmp_path), ecraser=True)
    assert (tmp_path / "etude.html").read_text(encoding="utf-8") != "ancien"


@pytest.mark.parametrize("kwargs, message", [
    ({"dossier_sortie": "relatif"}, "chemin absolu"),
    ({"formats": ["pdf"]}, "Format\\(s\\) inconnu"),
    ({"nom": "../evasion"}, "Nom de fichier invalide"),
])
def test_exporter_refus(tmp_path, kwargs, message):
    args = {"dossier_sortie": str(tmp_path), **kwargs}
    with pytest.raises(ErreurOutil, match=message):
        outils.exporter(PARAMS, **args)


def test_aller_retour_urb(tmp_path):
    """Une étude exportée en .urb puis rouverte donne le même dimensionnement."""
    fichier = outils.exporter(PARAMS, str(tmp_path), nom="lilas", formats=["urb"])["fichiers"][0]
    p = outils.ouvrir_etude(fichier)["parametres"]
    assert (p["plate_forme"], p["station"], p["taille_agglo"], p["titre"]) == \
        ("PF2", "Toulouse", "moyenne", "Rue des Lilas")
    r = outils.calculer_etude(fichier, dossier_sortie=str(tmp_path / "notes"), formats=["html"])
    assert r["donnees"]["resultats"] == outils.dimensionner(PARAMS)["donnees"]["resultats"]
    assert [Path(f).name for f in r["fichiers"]] == ["lilas.html"]
    assert outils.calculer_etude(fichier)["fichiers"] == []


def test_ouvrir_etude_correspondances_vb6(tmp_path):
    """Indices du VB6 : PF 4 = PF2+, station en base 1, agglo 2 = grande, pente « Infinie » (très gélif),
    a = 0,14 traitée."""
    from structurb.catalogue import ouvrir_fichier_structures
    from structurb.gel import STATIONS_METEO

    cat = ouvrir_fichier_structures(RACINE / "Certu.str")
    i = next(i for i, s in enumerate(cat.structures) if s.abrege.strip() == "Pavés/GNT")
    fichier = tmp_path / "vb6.urb"
    ecrire_urb(fichier, EtudeUrb(
        titre="Essai", type_voie="desserte", qualite="Q2", trafic_initial="25", duree_service=30,
        croissance_pct=1, num_index_structure=cat.structures[i].num_index, cam="0.2", indice_pf=4,
        hiver="HC", indice_station=3, taille_agglo=2, pente_sol="Infinie", coef_a=0.14,
        epaisseur_non_gelive=10, indice_gel_perso=150, util_indice_gel_perso=1,
    ))
    r = outils.ouvrir_etude(str(fichier))
    assert r["etude"]["qualite"] == "Q2"
    p = r["parametres"]
    assert p["index"] == i and p["plate_forme"] == "PF2+" and p["station"] == STATIONS_METEO[2].nom
    assert p["taille_agglo"] == "grande" and p["hiver"] == "HC" and p["pente_sol_pourcent"] == "infinie"
    assert p["couche_forme_traitee"] is True and p["epaisseur_non_gelive_cm"] == 10
    assert p["indice_gel_perso"] == 150 and p["cam"] == 0.2 and p["trafic_initial_pl"] == 25


def test_pente_infinie_sol_tres_gelif():
    """« infinie » = sol très gélif (MsgInfinie du VB6, Qg = 0) : le gel est vérifié comme avec math.inf."""
    import math

    from structurb.etude import dimensionner_etude
    from structurb.page import _catalogues

    r = outils.dimensionner({**PARAMS, "pente_sol_pourcent": "infinie"})
    assert r["donnees"]["entrees"]["pente_sol_pourcent"] == "infinie"
    json.dumps(r, allow_nan=False)
    cat, mts = _catalogues(str(RACINE))
    s = cat.structures[r["donnees"]["entrees"]["index"]]
    attendu = dimensionner_etude(cat, mts, s, type_voie="desserte", trafic_initial_pl=12, croissance_pct=2,
                                 duree_ans=20, plate_forme="PF2", station="Toulouse", taille_agglo="moyenne",
                                 pente_sol_pourcent=math.inf)
    assert r["mesures"]["indice_gel_admissible_q1"] == attendu.gel_q1.indice_gel_adm
    assert r["mesures"]["indice_gel_admissible_q1"] < outils.dimensionner(PARAMS)["mesures"]["indice_gel_admissible_q1"]


def test_export_tous_formats_pente_infinie(tmp_path):
    """Relecture Gemini (pont n° 327) : la note Markdown recalculait avec "infinie" (texte) au lieu de math.inf."""
    r = outils.exporter({**PARAMS, "pente_sol_pourcent": "infinie"}, str(tmp_path), formats=list(outils.FORMATS))
    assert len(r["fichiers"]) == len(outils.FORMATS)
    note = (tmp_path / "etude.md").read_text(encoding="utf-8")
    assert "Vérification au gel" in note and f"I_adm = {r['mesures']['indice_gel_admissible_q1']}" in note


@pytest.mark.parametrize("pente, texte, type_sol", [
    (0.5, "0.5", 1), (0.4, "0.4", 2), (0.05, "0.05", 3), ("infinie", "Infinie", 1), (None, "Infinie", 1),
])
def test_export_urb_pente_et_type_de_sol(tmp_path, pente, texte, type_sol):
    """Type de sol d'après la pente (TextPente_LostFocus : > 0,4 très gélif, <= 0,05 non gélif) ; « Infinie »
    écrit comme MsgInfinie, seule valeur non numérique que le VB6 relit."""
    from structurb.urb import lire_urb

    p = {**PARAMS, "pente_sol_pourcent": pente}
    if pente is None:
        del p["pente_sol_pourcent"]
    r = outils.exporter(p, str(tmp_path), formats=["urb"])
    e = lire_urb(r["fichiers"][0])
    assert (e.pente_sol, e.type_gel_sol) == (texte, type_sol)
    assert any("Infinie" in a["message"] for a in r["alertes"]) == (pente is None)


def test_ouvrir_etude_erreurs(tmp_path):
    with pytest.raises(ErreurOutil, match="chemin absolu"):
        outils.ouvrir_etude("etude.urb")
    with pytest.raises(ErreurOutil, match="n’existe pas"):
        outils.ouvrir_etude(str(tmp_path / "absente.urb"))
    faux = tmp_path / "faux.urb"
    faux.write_text("pas une étude\n", encoding="cp1252")
    with pytest.raises(ErreurOutil, match="illisible"):
        outils.ouvrir_etude(str(faux))
    autre = tmp_path / "etude.txt"
    autre.write_text("x", encoding="utf-8")
    with pytest.raises(ErreurOutil, match="type attendu"):
        outils.ouvrir_etude(str(autre))


# ---------------------------------------------------------------------------------------------------- à travers MCP
def test_serveur_mcp(tmp_path):
    pytest.importorskip("mcp.server.mcpserver")
    from mcp.server.mcpserver.exceptions import ToolError

    from structurb.serveur_mcp.serveur import serveur

    s = serveur()

    async def scenario():
        noms = {t.name for t in await s.list_tools()}
        assert noms == NOMS_OUTILS | {"a_propos"}
        texte = str(await s.call_tool("a_propos", {}))
        assert "StructUrb" in texte and VERSION_SOCLE in texte and "YannFR81" in texte
        with pytest.raises(ToolError, match="Classe de plate-forme"):
            await s.call_tool("dimensionner", {"parametres": {**PARAMS, "plate_forme": "PF9"}})
        assert "Pavés/GNT" in str(await s.call_tool("dimensionner", {"parametres": PARAMS}))
        (tmp_path / "etude.html").write_text("ancien", encoding="utf-8")
        with pytest.raises(ToolError, match="ecraser=True"):
            await s.call_tool("exporter", {"parametres": PARAMS, "dossier_sortie": str(tmp_path)})
    asyncio.run(scenario())


def test_serveur_stdio(tmp_path):
    """``python -m structurb.serveur_mcp`` répond en JSON-RPC sur stdin / stdout (une requête à la fois : le serveur
    s’arrête dès que stdin est fermé)."""
    pytest.importorskip("mcp.server.mcpserver")
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "dimensionner", "arguments": {"parametres": PARAMS}}},
    ]
    env = {**os.environ, "STRUCTURB_CATALOGUE": str(RACINE), "PYTHONPATH": str(RACINE / "structurb-python")}
    proc = subprocess.Popen([sys.executable, "-m", "structurb.serveur_mcp"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(tmp_path), env=env)
    reponses = {}
    try:
        for m in messages:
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
    assert 3 in reponses, erreurs.decode("utf-8", "replace")
    assert reponses[1]["result"]["serverInfo"]["name"] == "structurb"
    assert len(reponses[2]["result"]["tools"]) == len(NOMS_OUTILS) + 1
    assert not reponses[3]["result"].get("isError") and "Pavés/GNT" in reponses[3]["result"]["content"][0]["text"]
