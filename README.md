# Contrôle qualité de données géographiques

Outil Python conçu pour **détecter automatiquement des anomalies dans un fichier CSV de structures géolocalisées** avant son utilisation dans un SIG, une analyse ou une chaîne de traitement.

Le projet illustre une démarche de **Data Analyst** : compréhension du besoin, formalisation de règles de qualité, automatisation des contrôles et production de résultats exploitables.

## Le projet en 30 secondes

| Élément | Description |
|---|---|
| **Objectif** | Fiabiliser un jeu de données géographiques avant son exploitation |
| **Données analysées** | Fichier CSV contenant des données administratives et des coordonnées |
| **Traitement** | Nettoyage, contrôles de cohérence et détection d’anomalies |
| **Résultats** | Données nettoyées, rapport d’anomalies et synthèse JSON |
| **Outils** | Python, pandas, pyproj |

> Les contrôles intégrés constituent des exemples. Ils doivent être adaptés à la structure des données, au territoire étudié et aux règles métier propres à chaque projet.

## Problème traité

Un fichier peut être techniquement lisible tout en contenant des données qui faussent les analyses : champs manquants, doublons, formats incorrects, coordonnées inversées ou confusion entre systèmes de coordonnées.

Le script permet d’identifier ces anomalies avant l’intégration des données dans un SIG ou un outil décisionnel.

## Contrôles réalisés

- présence des colonnes obligatoires ;
- valeurs manquantes ;
- doublons d’identifiant ;
- doublons métier sur le nom, l’adresse et le code postal ;
- format des codes postaux et des codes INSEE ;
- cohérence simple entre code postal et code INSEE ;
- validité numérique des coordonnées ;
- coordonnées probablement saisies en WGS 84 alors que Lambert-93 est attendu ;
- inversion probable des coordonnées X et Y ;
- coordonnées situées hors de la zone géographique attendue.

Le système de coordonnées attendu par défaut est **RGF93 / Lambert-93 — EPSG:2154**.

## Fonctionnement

```text
Fichier CSV
    │
    ▼
Lecture et normalisation
    │
    ▼
Contrôles métier et géographiques
    │
    ▼
Détection des anomalies
    │
    ├── donnees_nettoyees.csv
    ├── anomalies.csv
    └── synthese.json
```

## Compétences mises en œuvre

| Compétence | Application dans le projet |
|---|---|
| Analyse et qualité des données | Définition et automatisation de règles de contrôle |
| Préparation des données | Nettoyage et normalisation avec pandas |
| Détection d’anomalies | Valeurs manquantes, doublons et incohérences |
| Géomatique | Contrôle de Lambert-93, WGS 84 et des coordonnées |
| Restitution | Production de fichiers CSV et JSON exploitables |
| Automatisation | Paramétrage en ligne de commande et journalisation |

## Résultats produits

Le programme crée un dossier de résultats contenant :

- **`donnees_nettoyees.csv`** : données normalisées et coordonnées de contrôle ;
- **`anomalies.csv`** : une ligne par anomalie détectée, avec le champ concerné et un message explicatif ;
- **`synthese.json`** : indicateurs globaux, dont le nombre d’anomalies, les lignes concernées et le taux de complétude.

## Installation

Prérequis : Python 3.10 ou version ultérieure.

```bash
pip install -r requirements.txt
```

## Exécution

```bash
python controle_qualite_geodata.py exemple_structures_lambert93.csv
```

Pour choisir le dossier de sortie :

```bash
python controle_qualite_geodata.py exemple_structures_lambert93.csv --output-dir resultats
```

Le séparateur, l’encodage, le système de coordonnées attendu et les noms des colonnes X/Y peuvent également être paramétrés :

```bash
python controle_qualite_geodata.py --help
```

## Limites et adaptations

Ce projet est une démonstration sur un jeu de données géographiques français. Les règles ne constituent pas un référentiel universel.

Dans un contexte réel, il conviendrait notamment d’adapter :

- les colonnes obligatoires ;
- les règles de doublons ;
- les formats attendus ;
- l’emprise géographique ;
- le système de coordonnées ;
- les règles de cohérence métier ;
- les seuils de criticité et les indicateurs de restitution.

## Principales bibliothèques

- **pandas** : lecture, préparation et contrôle des données tabulaires ;
- **pyproj** : gestion et transformation des systèmes de coordonnées ;
- bibliothèques standards Python : `argparse`, `dataclasses`, `json`, `logging`, `pathlib` et `re`.

## Auteur

**Augustin LEQUAI**

Projet de démonstration orienté Data Analyst, consacré à la qualité et à la fiabilisation de données géographiques.
