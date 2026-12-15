# structurb-python

Portage Python fidèle du moteur de calcul de **Struct-Urb** (CERTU / CEREMA), logiciel de dimensionnement des structures de chaussées urbaines par catalogue.

## Modules disponibles

- `structurb.trafic` : trafic cumulé, trafic initial, bornes par type de voie, CAM préconisé et majorations, nombre d'essieux équivalents `NE` (`vb_clng`, `_vb_csng`).
- `structurb.gel` : 84 stations météo, indice de gel de référence (et `indice_personnel`), `Qng`, `Qg`, indice de gel admissible (mode VB6 `Kcr = 0.6` et option `norme_2019=True` NF P 98-086 `Kcr = 0.7`), vérification au gel.
- `structurb.catalogue` : lecture binaire des catalogues `Certu.str` (69 structures, 14 matériaux base/fondation) et `Certu.mts` (10 matériaux de surface).
- `structurb.epaisseur` : `ne_theorique_et_indice`, `epaisseur_possible`, `rechercher_epaisseur` (Q1/Q2), option `epaisseurs_pour_gel(..., fidele_vb6=True|False)`.
- `structurb.etude` : orchestrateur complet `dimensionner_etude`, filtrage `structures_compatibles`, `compositions_surface_compatibles`.
- `structurb.urb` : lecture/écriture des fichiers d'étude `*.urb` (`lire_urb`, `ecrire_urb`) et génération de note de calcul Markdown (`formater_note_calcul`).
- `structurb.serveur_mcp` : serveur MCP (stdio) pour piloter le moteur depuis un assistant IA (voir plus bas).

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

`structurb.serveur_mcp` expose le moteur de calcul en [MCP](https://modelcontextprotocol.io) (transport stdio,
sans interface graphique) : un assistant IA peut dimensionner une chaussée, ouvrir une étude `.urb` et écrire la
note ou la coupe. Il repose sur le SDK Python officiel `mcp` (versions 1.x et 2.x), qui demande Python 3.10 ou plus.

```bash
cd structurb-python
pip install ".[mcp]"           # ou : pip install mcp
python -m structurb.serveur_mcp  # le serveur attend un client MCP sur stdin / stdout
```

Outils :

| Outil | Rôle |
| --- | --- |
| `lister_structures` | structures du catalogue CERTU (index, abrégé, famille, plage de NE, types de voie) |
| `lister_stations` | 84 stations météo et indices de gel HE / HRNE / HC |
| `aide` | aide du logiciel d’origine et documentation du portage |
| `dimensionner` | calcul complet (trafic, CAM, NE, épaisseurs Q1 / Q2, gel), JSON `structurb-note/1` et résumé |
| `exporter` | écrit la note HTML, la coupe DXF, la note Markdown, le JSON ou l’étude `.urb` |
| `ouvrir_etude` | lit un fichier `.urb` et rend les paramètres de calcul correspondants |
| `calculer_etude` | ouvre un `.urb` et le dimensionne |

Les paramètres de `dimensionner` et `exporter` sont ceux de la page autonome (`type_voie`, `structure` ou `index`,
`trafic_initial_pl`, `plate_forme`, `station`, `pente_sol_pourcent`, etc.), plus `cam` pour imposer un CAM.
`exporter` et `ouvrir_etude` demandent un **chemin absolu** ; l’extension doit correspondre au format
(`.html`, `.dxf`, `.md`, `.json`, `.urb`) et **un fichier existant n’est remplacé qu’avec `ecraser: true`**.
Le PDF n’est pas produit directement : imprimer la note HTML (mise en page A4).

Les catalogues `Certu.str` et `Certu.mts` sont cherchés dans le dossier courant puis à la racine du dépôt ;
la variable d’environnement `STRUCTURB_CATALOGUE` permet d’indiquer leur dossier.

### Déclarer le serveur

Claude Code, Claude Desktop (`claude_desktop_config.json`) et Antigravity (`mcp_config.json`, menu
*MCP Servers › Manage MCP Servers › View raw config*) utilisent le même bloc `mcpServers`. Adapter les chemins :
`command` désigne un Python 3.10+ où `mcp` est installé.

```json
{
  "mcpServers": {
    "structurb": {
      "command": "C:\\chemin\\vers\\python.exe",
      "args": ["-m", "structurb.serveur_mcp"],
      "env": {
        "PYTHONPATH": "D:\\chemin\\vers\\territoires-ville.StructUrb\\structurb-python",
        "STRUCTURB_CATALOGUE": "D:\\chemin\\vers\\territoires-ville.StructUrb"
      }
    }
  }
}
```

Si le paquet est installé (`pip install ".[mcp]"`), `PYTHONPATH` est inutile ; la commande `structurb-mcp`
remplace aussi `python -m structurb.serveur_mcp`.

Avec [uv](https://docs.astral.sh/uv/), sans rien installer dans un Python existant :

```json
{
  "mcpServers": {
    "structurb": {
      "command": "uv",
      "args": ["run", "--no-project", "--python", "3.12", "--with", "mcp", "--directory",
               "D:\\chemin\\vers\\territoires-ville.StructUrb\\structurb-python",
               "python", "-m", "structurb.serveur_mcp"]
    }
  }
}
```

Dans Claude Code, la même déclaration peut se faire en ligne de commande (portée utilisateur) :

```bash
claude mcp add structurb --scope user --env STRUCTURB_CATALOGUE="D:\chemin\vers\territoires-ville.StructUrb" -- uv run --no-project --python 3.12 --with mcp --directory "D:\chemin\vers\territoires-ville.StructUrb\structurb-python" python -m structurb.serveur_mcp
```

Redémarrer ensuite le client (ou recharger les serveurs MCP) : les outils apparaissent sous le nom `structurb`.

## Signature

**Pour une fonction publique augmentée, pas remplacée.**

Développé par YannFR81, agent territorial au sein d’un conseil départemental, avec Claude, IA d’Anthropic, et Gemini Antigravity Hydrogen, IA de Google : l’agent a posé le besoin, piloté et tranché ; Claude et Gemini ont codé en binôme, chacun relisant le travail de l’autre. Portage du logiciel Struct-Urb (CERTU / Cerema), publié dans un fork du dépôt du Cerema (github.com/YannFR81/territoires-ville.StructUrb). Licence GNU GPL v3, comme l’original ; outil fourni sans garantie, résultats à vérifier par le projeteur.

Les couleurs de la page autonome et de la note de calcul (orange `#DD590A`, bleu `#5E99C5`, vert `#179D87`, lie-de-vin `#7F0541`) sont celles de l’outil `dimensionnement-burmister/` ; elles sont définies une seule fois dans `structurb/signature.py`.

## Lancer les tests

```bash
cd structurb-python
python -m pytest -q
```
