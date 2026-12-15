# structurb-python

Portage Python fidèle du moteur de calcul de **Struct-Urb** (CERTU / CEREMA), logiciel de dimensionnement des structures de chaussées urbaines par catalogue.

## Modules disponibles

- `structurb.trafic` : trafic cumulé, trafic initial, bornes par type de voie, CAM préconisé et majorations, nombre d'essieux équivalents `NE` (`vb_clng`, `_vb_csng`).
- `structurb.gel` : 84 stations météo, indice de gel de référence (et `indice_personnel`), `Qng`, `Qg`, indice de gel admissible (mode VB6 `Kcr = 0.6` et option `norme_2019=True` NF P 98-086 `Kcr = 0.7`), vérification au gel.
- `structurb.catalogue` : lecture binaire des catalogues `Certu.str` (69 structures, 14 matériaux base/fondation) et `Certu.mts` (10 matériaux de surface).
- `structurb.epaisseur` : `ne_theorique_et_indice`, `epaisseur_possible`, `rechercher_epaisseur` (Q1/Q2), option `epaisseurs_pour_gel(..., fidele_vb6=True|False)`.
- `structurb.etude` : orchestrateur complet `dimensionner_etude`, filtrage `structures_compatibles`, `compositions_surface_compatibles`.
- `structurb.urb` : lecture/écriture des fichiers d'étude `*.urb` (`lire_urb`, `ecrire_urb`) et génération de note de calcul Markdown (`formater_note_calcul`).
- `structurb.serveur_mcp` : serveur MCP (stdio) pour piloter le moteur depuis un assistant IA ([docs/mcp.md](docs/mcp.md)).

## Exemple rapide

```python
from structurb import (
    dimensionner_etude,
    ouvrir_fichier_mat_surface,
    ouvrir_fichier_structures,
)

cat_str = ouvrir_fichier_structures("../Certu.str")
cat_mts = ouvrir_fichier_mat_surface("../Certu.mts")
paves_gnt = cat_str.structures[49]

res = dimensionner_etude(
    catalogue_structures=cat_str,
    catalogue_surfaces=cat_mts,
    structure=paves_gnt,
    type_voie="desserte",
    trafic_initial_pl=12,
    croissance_pct=2,
    duree_ans=20,
    plate_forme="PF2",
    station="Toulouse",
    hiver="HRNE",
    taille_agglo="moyenne",
    pente_sol_pourcent=0.5,
)
print(res.ne_equivalent, res.epaisseur.q1.epaisseurs, res.gel_q1)
```

## Ligne de commande

```bash
cd structurb-python
python -m structurb structures --voie desserte
python -m structurb stations
python -m structurb etude --structure "Pavés/GNT" --voie desserte --trafic 12 --croissance 2 --duree 20     --pf PF2 --station Toulouse --agglo moyenne --pente 0.5     --titre "Rue des Lilas" --html note.html --dxf coupe.dxf
```

- `--html` : note de calcul HTML autonome, imprimable en A4 (coupes Q1 / Q2 en SVG). Elle contient aussi un bloc
  JSON `structurb-donnees` (format `structurb-note/1`) avec les entrées et les résultats, lisible par un tableur,
  un script ou un assistant IA du navigateur.
- `--dxf` : coupe de chaussée annotée au format DXF R12 (AutoCAD, COVADIS, LibreCAD), un calque par couche,
  unité au choix (`--unite m|cm|mm`, mètre par défaut).
- `--norme-2019`, `--epaisseurs-catalogue` : options du calcul au gel ; `--index` choisit une structure par sa position.

## Page autonome (navigateur)

```bash
python -m structurb page --sortie structurb.html
```

Un seul fichier HTML : le moteur Python et les catalogues y sont embarqués, et le calcul s’exécute dans le navigateur
grâce à [Pyodide](https://pyodide.org) (version figée, chargée depuis Internet au premier usage). Aucune donnée n’est envoyée.

- Formulaire balisé (étiquettes, `name` et `id` stables, zone de résultat annoncée) : une personne ou un assistant IA
  du navigateur peut le remplir et lancer le calcul.
- Interface JavaScript : `await window.structurb.calculer({structure: "Pavés/GNT", type_voie: "desserte",
  trafic_initial_pl: 12, plate_forme: "PF2", station: "Toulouse", pente_sol_pourcent: 0.5})`, ainsi que
  `window.structurb.structures(type_voie)` et `window.structurb.stations()`.
- Outil `dimensionner_chaussee` décrit en JSON Schema (bloc `#structurb-outil`) et déclaré via `navigator.modelContext`
  (WebMCP, expérimental) quand le navigateur le propose.
- Téléchargement de la note HTML et de la coupe DXF.
- Aide en ligne : aide du logiciel d’origine (CERTU) dans chaque rubrique du formulaire, et documentation
  (fonctionnement du calcul, place de la norme NF P98-086, utilisation, limites) en bas de page ;
  `window.structurb.aide(sujet)` pour les assistants IA ; `python -m structurb aide [sujet]` en console.

## Serveur MCP (Claude, Antigravity et autres assistants)

`python -m structurb.serveur_mcp` (dépendance facultative `pip install ".[mcp]"`, SDK `mcp` 2.x) expose le moteur
en MCP, transport stdio : catalogue, stations, dimensionnement, fichiers `.urb`, note HTML et coupe DXF.
Installation, déclaration dans Claude Code, Claude Desktop et Antigravity, liste des outils et structure commune aux
portages du CEREMA : voir [docs/mcp.md](docs/mcp.md).

## Signature

**Pour une fonction publique augmentée, pas remplacée.**

Développé par YannFR81, agent territorial au sein d’un conseil départemental, avec Claude, IA d’Anthropic, et Gemini Antigravity Hydrogen, IA de Google : l’agent a posé le besoin, piloté et tranché ; Claude et Gemini ont codé en binôme, chacun relisant le travail de l’autre. Portage du logiciel Struct-Urb (CERTU / Cerema), publié dans un fork du dépôt du Cerema (github.com/YannFR81/territoires-ville.StructUrb). Licence GNU GPL v3, comme l’original ; outil fourni sans garantie, résultats à vérifier par le projeteur.

Les couleurs de la page autonome et de la note de calcul (orange `#DD590A`, bleu `#5E99C5`, vert `#179D87`, lie-de-vin `#7F0541`) sont celles de l’outil `dimensionnement-burmister/` ; elles sont définies une seule fois dans `structurb/signature.py`.

## Lancer les tests

```bash
cd structurb-python
python -m pytest -q
```
