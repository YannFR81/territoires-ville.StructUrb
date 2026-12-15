# Serveur MCP de Struct-Urb

Le serveur MCP permet à un agent (Claude, Antigravity…) de piloter le moteur de Struct-Urb : catalogue CERTU des
structures, stations météo, dimensionnement (trafic, NE, épaisseurs Q1 / Q2, gel), fichiers d’étude `.urb`, note de
calcul et coupe DXF. Il appelle directement le moteur Python, sans interface.

## Installer et lancer

```
pip install -e ".[mcp]"           # dans structurb-python/ ; SDK mcp 2.x, Python 3.10 ou plus
python -m structurb.serveur_mcp   # serveur en stdio (ou la commande structurb-mcp)
```

Les catalogues `Certu.str` et `Certu.mts` sont cherchés dans le dossier courant puis à la racine du dépôt ; la
variable d’environnement `STRUCTURB_CATALOGUE` indique un autre dossier.

## Déclarer le serveur

**Claude Code** (une fois, dans un terminal) :

```
claude mcp add structurb -- C:\chemin\vers\python.exe -m structurb.serveur_mcp
```

**Claude Desktop** (`claude_desktop_config.json`) et **Antigravity** (`mcp_config.json`), section `mcpServers` :

```json
{
  "mcpServers": {
    "structurb": {
      "command": "C:\\chemin\\vers\\python.exe",
      "args": ["-m", "structurb.serveur_mcp"]
    }
  }
}
```

`python.exe` est celui d’un environnement où Struct-Urb est installé avec `pip install -e ".[mcp]"` : le serveur
se lance alors de n’importe quel dossier (tous les clients ne prennent pas en charge la clé `cwd`), et les catalogues
sont trouvés à la racine du dépôt. Sans rien installer, avec
[uv](https://docs.astral.sh/uv/) : `"command": "uv"` et
`"args": ["run", "--no-project", "--python", "3.12", "--with", "mcp>=2,<3", "--directory",
"D:\\chemin\\vers\\territoires-ville.StructUrb\\structurb-python", "python", "-m", "structurb.serveur_mcp"]`
(`--no-project` évite que uv crée `.venv` et `uv.lock` dans le dépôt).

## Outils

| Outil | Rôle |
|---|---|
| `a_propos` | Logiciel, version, origine CEREMA, auteur du portage, version du socle (commun à tous les serveurs) |
| `structures` | Structures du catalogue CERTU (index, abrégé, famille, plage de NE, types de voie), filtre par type de voie |
| `stations` | Stations météo et indices de gel HE / HRNE / HC, recherche par nom ou département |
| `aide` | Aide du logiciel d’origine (CERTU) et documentation du portage |
| `dimensionner` | Calcul complet : `mesures` (trafic cumulé, CAM, NE, indices de gel), `alertes`, `rapport`, `donnees` (JSON « structurb-note/1 ») |
| `exporter` | Même calcul, et fichiers écrits dans `dossier_sortie` : note HTML (à imprimer en PDF), coupe DXF, note Markdown, JSON, étude `.urb` |
| `ouvrir_etude` | Fichier d’étude `.urb` : contenu et paramètres de calcul correspondants |
| `calculer_etude` | Fichier `.urb` dimensionné, et fichiers écrits si `dossier_sortie` est donné |

Les paramètres de `dimensionner` et `exporter` sont ceux de la page autonome (`type_voie`, `structure` ou `index`,
`trafic_initial_pl`, `plate_forme`, `station`, `pente_sol_pourcent`…), plus `cam` pour imposer un CAM. Les chemins
sont absolus. Aucun fichier existant n’est remplacé sans `ecraser=True` (rien n’est écrit dans ce cas). Les erreurs
sont rendues en français, sans trace Python. Il n’y a pas de `verdict` : Struct-Urb rend des épaisseurs et une
vérification au gel, signalées dans `alertes` quand elles ne sont pas satisfaites.

## Structure commune aux serveurs MCP des logiciels du CEREMA

Tous les portages de YannFR81 (Giration, StructUrb, Girabase…) ont la même structure, pour qu’un serveur se
duplique d’un logiciel à l’autre :

```
<paquet>/serveur_mcp/
  socle.py      identique dans chaque dépôt (VERSION_SOCLE en tête)
  outils.py     propre au logiciel : fonctions Python pures, sans import de mcp, qui rendent des dict ;
                la liste OUTILS à la fin ; erreurs prévues : ErreurOutil (message en français)
  serveur.py    fiche Logiciel (nom, version, origine, description, instructions, dépôt) et main()
  __main__.py   python -m <paquet>.serveur_mcp
tests/test_mcp.py   empreinte du socle, outils appelés en direct, puis à travers le SDK mcp
docs/mcp.md         ce plan : installer, déclarer, outils, structure commune
```

Conventions :

- SDK `mcp` 2.x (`MCPServer`), transport stdio ; dépendance facultative `[mcp]` ;
- noms des outils en français, sans préfixe (le client les range déjà sous le nom du serveur) ; la docstring de
  chaque fonction sert de description à l’agent ;
- paramètres communs : `chemin` (fichier d’entrée), `dossier_sortie`, `ecraser`, `systeme` (L93, CC42…CC50) ;
- résultats communs quand ils ont un sens : `verdict`, `mesures`, `alertes`, `fichiers`, `rapport` ;
- textes en français, apostrophe typographique ’.

### Mettre à jour le socle

La référence est `giration/serveur_mcp/socle.py`. Pour la changer :

1. modifier le fichier dans Giration et augmenter `VERSION_SOCLE` ;
2. calculer la nouvelle empreinte (SHA-256 du fichier avec des fins de ligne LF) et l’ajouter à `EMPREINTES_SOCLE`
   dans `tests/test_mcp.py` ;
3. recopier `socle.py` et le dictionnaire `EMPREINTES_SOCLE` dans les autres dépôts.

Le test `test_socle_copie_conforme` échoue si une copie a été retouchée ou n’a pas été mise à jour.
