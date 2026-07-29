# Note technique — contrôle du système de coordonnées

## Référentiel retenu

Le scénario de démonstration suppose que les données entrantes doivent être exprimées en **RGF93 / Lambert-93 (EPSG:2154)**, référentiel projeté couramment utilisé pour les données nationales en France métropolitaine.

Le script transforme temporairement les coordonnées vers **WGS 84 (EPSG:4326)** pour vérifier leur position géographique.

## Logique des contrôles

### 1. Format numérique

Les colonnes `x` et `y` doivent être convertibles en nombres. Les virgules décimales sont acceptées.

### 2. Détection probable du WGS 84

Lorsque le SCR attendu est projeté, une paire comprise dans les plages longitude/latitude usuelles est signalée comme probablement exprimée en degrés.

Exemple : `2.30 ; 48.89` est plausible en WGS 84, mais incompatible avec une saisie Lambert-93 attendue en mètres.

### 3. Détection d’une inversion X/Y

Le script compare deux transformations :

- transformation normale de `(x, y)` ;
- transformation de `(y, x)`.

Une inversion est suspectée lorsque la première position est hors de France et que la seconde y revient.

### 4. Contrôle de domaine

Les points numériques sont transformés vers WGS 84. Une anomalie est générée lorsqu’ils se situent hors de l’emprise indicative retenue pour la France métropolitaine et la Corse.

## Interprétation

Ces contrôles détectent des incohérences fortes, mais ne prouvent pas formellement le SCR d’un CSV. Plusieurs projections peuvent produire des coordonnées métriques comparables. Pour certifier le référentiel, il faut disposer d’une métadonnée explicite ou comparer les données à un référentiel spatial connu.

## Évolutions possibles

- prise en charge directe des GeoPackage, Shapefile et GeoJSON avec lecture du SCR déclaré ;
- jointure spatiale avec les contours administratifs ;
- contrôle de cohérence entre point, commune, code postal et code INSEE ;
- rapport HTML ou tableau de bord Power BI ;
- tests unitaires automatisés.
