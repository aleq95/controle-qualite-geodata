#!/usr/bin/env python3
"""Contrôle qualité d'un fichier CSV de structures géolocalisées.

Référentiel attendu par défaut : RGF93 / Lambert-93 (EPSG:2154).

Le script contrôle :
- la structure du fichier et les champs obligatoires ;
- les valeurs manquantes et les formats administratifs ;
- les doublons d'identifiant et les doublons métier ;
- le caractère numérique des coordonnées X/Y ;
- la cohérence des coordonnées avec le SCR attendu ;
- les coordonnées probablement saisies en WGS 84 ;
- les coordonnées X/Y probablement inversées ;
- la position des points dans la zone géographique attendue ;
- une cohérence départementale simple entre code postal et code INSEE.

Sorties :
- donnees_nettoyees.csv ;
- anomalies.csv ;
- synthese.json.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

import pandas as pd
from pyproj import CRS, Transformer
from pyproj.exceptions import CRSError, ProjError

LOGGER = logging.getLogger("controle_qualite_geodata")

DEFAULT_EXPECTED_CRS = "EPSG:2154"
DEFAULT_REQUIRED_COLUMNS = (
    "identifiant",
    "nom",
    "adresse",
    "code_postal",
    "code_insee",
    "x",
    "y",
)

POSTAL_CODE_RE = re.compile(r"^(?:0[1-9]|[1-8]\d|9[0-8])\d{3}$")
INSEE_CODE_RE = re.compile(r"^(?:\d{5}|2[AB]\d{3})$")

# Domaine indicatif couvrant la France métropolitaine et la Corse en WGS 84.
FRANCE_WGS84_BOUNDS = {
    "longitude_min": -5.5,
    "longitude_max": 10.0,
    "latitude_min": 41.0,
    "latitude_max": 51.6,
}


@dataclass(frozen=True)
class QualitySummary:
    input_file: str
    expected_crs: str
    expected_crs_name: str
    row_count: int
    column_count: int
    anomaly_count: int
    rows_with_anomalies: int
    duplicate_id_count: int
    duplicate_record_count: int
    missing_coordinate_count: int
    invalid_coordinate_count: int
    suspected_wgs84_count: int
    suspected_xy_swap_count: int
    out_of_expected_area_count: int
    completeness_rate_pct: float


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Contrôle qualité d'un CSV de structures géolocalisées. "
            "Le SCR attendu est RGF93 / Lambert-93 par défaut."
        )
    )
    parser.add_argument("input_csv", type=Path, help="Chemin du fichier CSV à contrôler.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("resultats_controle"),
        help="Dossier de sortie (défaut : resultats_controle).",
    )
    parser.add_argument(
        "--expected-crs",
        default=DEFAULT_EXPECTED_CRS,
        help="SCR attendu au format EPSG (défaut : EPSG:2154).",
    )
    parser.add_argument(
        "--x-column",
        default="x",
        help="Nom de la colonne X/Est (défaut : x).",
    )
    parser.add_argument(
        "--y-column",
        default="y",
        help="Nom de la colonne Y/Nord (défaut : y).",
    )
    parser.add_argument(
        "--separator",
        default=",",
        help="Séparateur du CSV d'entrée (défaut : virgule).",
    )
    parser.add_argument(
        "--encoding",
        default="utf-8-sig",
        help="Encodage du CSV d'entrée (défaut : utf-8-sig).",
    )
    return parser.parse_args()


def normalize_column_name(name: object) -> str:
    return str(name).strip().lower()


def normalize_text(series: pd.Series) -> pd.Series:
    """Supprime les espaces superflus et convertit les chaînes vides en NA."""
    normalized = series.astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
    return normalized.replace("", pd.NA)


def load_and_prepare_csv(path: Path, separator: str, encoding: str) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(f"Fichier introuvable : {path}")

    try:
        df = pd.read_csv(
            path,
            sep=separator,
            encoding=encoding,
            dtype="string",
            keep_default_na=True,
        )
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"Impossible de lire le fichier avec l'encodage {encoding!r}."
        ) from exc
    except pd.errors.ParserError as exc:
        raise ValueError(
            "Le fichier CSV est mal formé ou le séparateur indiqué est incorrect."
        ) from exc

    df.columns = [normalize_column_name(column) for column in df.columns]
    duplicated_columns = df.columns[df.columns.duplicated()].tolist()
    if duplicated_columns:
        raise ValueError(
            "Colonnes dupliquées après normalisation : " + ", ".join(duplicated_columns)
        )

    for column in df.columns:
        df[column] = normalize_text(df[column])

    return df


def validate_columns(df: pd.DataFrame, required_columns: Iterable[str]) -> None:
    missing = sorted(set(required_columns) - set(df.columns))
    if missing:
        raise ValueError("Colonnes obligatoires absentes : " + ", ".join(missing))


def parse_crs(value: str) -> CRS:
    try:
        crs = CRS.from_user_input(value)
    except CRSError as exc:
        raise ValueError(f"SCR non reconnu : {value!r}.") from exc

    if not crs.is_projected:
        LOGGER.warning(
            "Le SCR attendu %s n'est pas projeté. Les contrôles Lambert-93 spécifiques "
            "seront adaptés au SCR fourni.",
            crs.to_string(),
        )
    return crs


def add_anomaly(
    anomalies: list[dict[str, object]],
    df: pd.DataFrame,
    mask: pd.Series,
    anomaly_type: str,
    field: str,
    message: str,
) -> None:
    """Ajoute une anomalie pour chaque enregistrement correspondant au masque."""
    valid_mask = mask.fillna(False)
    for index in df.index[valid_mask]:
        anomalies.append(
            {
                "numero_ligne_source": int(index) + 2,
                "identifiant": df.at[index, "identifiant"],
                "type_anomalie": anomaly_type,
                "champ": field,
                "valeur": df.at[index, field] if field in df.columns else pd.NA,
                "message": message,
            }
        )


def numeric_coordinates(
    df: pd.DataFrame, x_column: str, y_column: str
) -> tuple[pd.Series, pd.Series, pd.Series, pd.Series]:
    x_raw = df[x_column]
    y_raw = df[y_column]
    x = pd.to_numeric(x_raw.str.replace(",", ".", regex=False), errors="coerce")
    y = pd.to_numeric(y_raw.str.replace(",", ".", regex=False), errors="coerce")
    return x_raw, y_raw, x, y


def transform_coordinates(
    x: pd.Series,
    y: pd.Series,
    source_crs: CRS,
    target_crs: CRS,
) -> tuple[pd.Series, pd.Series]:
    """Transforme les coordonnées valides et conserve les index du DataFrame."""
    transformed_x = pd.Series(pd.NA, index=x.index, dtype="Float64")
    transformed_y = pd.Series(pd.NA, index=y.index, dtype="Float64")
    valid_mask = x.notna() & y.notna()

    if not valid_mask.any():
        return transformed_x, transformed_y

    transformer = Transformer.from_crs(source_crs, target_crs, always_xy=True)
    try:
        out_x, out_y = transformer.transform(
            x.loc[valid_mask].astype(float).to_numpy(),
            y.loc[valid_mask].astype(float).to_numpy(),
            errcheck=False,
        )
    except ProjError as exc:
        raise ValueError("La transformation des coordonnées a échoué.") from exc

    transformed_x.loc[valid_mask] = out_x
    transformed_y.loc[valid_mask] = out_y
    return transformed_x, transformed_y


def is_inside_france_wgs84(longitude: pd.Series, latitude: pd.Series) -> pd.Series:
    bounds = FRANCE_WGS84_BOUNDS
    return (
        longitude.between(bounds["longitude_min"], bounds["longitude_max"])
        & latitude.between(bounds["latitude_min"], bounds["latitude_max"])
    )


def detect_probable_wgs84(x: pd.Series, y: pd.Series, expected_crs: CRS) -> pd.Series:
    """Détecte des degrés longitude/latitude dans un fichier supposé projeté."""
    if not expected_crs.is_projected:
        return pd.Series(False, index=x.index)
    return x.between(-180, 180) & y.between(-90, 90)


def detect_probable_xy_swap(
    x: pd.Series,
    y: pd.Series,
    expected_crs: CRS,
) -> pd.Series:
    """Teste si l'inversion X/Y replace le point dans l'emprise attendue."""
    valid_mask = x.notna() & y.notna()
    result = pd.Series(False, index=x.index)
    if not valid_mask.any():
        return result

    normal_lon, normal_lat = transform_coordinates(x, y, expected_crs, CRS.from_epsg(4326))
    swapped_lon, swapped_lat = transform_coordinates(y, x, expected_crs, CRS.from_epsg(4326))

    normal_inside = is_inside_france_wgs84(normal_lon, normal_lat)
    swapped_inside = is_inside_france_wgs84(swapped_lon, swapped_lat)
    result.loc[valid_mask] = (~normal_inside.loc[valid_mask]) & swapped_inside.loc[valid_mask]
    return result


def run_quality_checks(
    df: pd.DataFrame,
    expected_crs: CRS,
    x_column: str,
    y_column: str,
) -> tuple[pd.DataFrame, pd.DataFrame, QualitySummary]:
    cleaned = df.copy()
    anomalies: list[dict[str, object]] = []
    required_columns = (
        "identifiant",
        "nom",
        "adresse",
        "code_postal",
        "code_insee",
        x_column,
        y_column,
    )
    missing_masks = {column: cleaned[column].isna() for column in required_columns}

    x_raw, y_raw, x, y = numeric_coordinates(cleaned, x_column, y_column)
    cleaned[x_column] = x
    cleaned[y_column] = y

    # Complétude.
    for column in required_columns:
        add_anomaly(
            anomalies,
            cleaned,
            missing_masks[column],
            "VALEUR_MANQUANTE",
            column,
            f"Le champ {column} est obligatoire.",
        )

    # Doublons.
    duplicate_id_mask = (
        cleaned["identifiant"].notna()
        & cleaned["identifiant"].duplicated(keep=False)
    )
    add_anomaly(
        anomalies,
        cleaned,
        duplicate_id_mask,
        "DOUBLON_IDENTIFIANT",
        "identifiant",
        "Cet identifiant apparaît plusieurs fois.",
    )

    duplicate_record_mask = (
        cleaned[["nom", "adresse", "code_postal"]].notna().all(axis=1)
        & cleaned.duplicated(subset=["nom", "adresse", "code_postal"], keep=False)
    )
    add_anomaly(
        anomalies,
        cleaned,
        duplicate_record_mask,
        "DOUBLON_FICHE",
        "nom",
        "Même combinaison nom, adresse et code postal détectée plusieurs fois.",
    )

    # Formats administratifs.
    invalid_postal_mask = (
        cleaned["code_postal"].notna()
        & ~cleaned["code_postal"].str.fullmatch(POSTAL_CODE_RE)
    )
    add_anomaly(
        anomalies,
        cleaned,
        invalid_postal_mask,
        "FORMAT_INVALIDE",
        "code_postal",
        "Le code postal doit contenir 5 chiffres et correspondre à un département français valide.",
    )

    cleaned["code_insee"] = cleaned["code_insee"].str.upper()
    invalid_insee_mask = (
        cleaned["code_insee"].notna()
        & ~cleaned["code_insee"].str.fullmatch(INSEE_CODE_RE)
    )
    add_anomaly(
        anomalies,
        cleaned,
        invalid_insee_mask,
        "FORMAT_INVALIDE",
        "code_insee",
        "Le code INSEE doit contenir 5 caractères, avec 2A/2B admis pour la Corse.",
    )

    # Coordonnées : absence et format.
    missing_coordinates_mask = x_raw.isna() | y_raw.isna()
    invalid_x_format_mask = x_raw.notna() & x.isna()
    invalid_y_format_mask = y_raw.notna() & y.isna()
    invalid_coordinate_format_mask = invalid_x_format_mask | invalid_y_format_mask

    add_anomaly(
        anomalies,
        cleaned,
        invalid_x_format_mask,
        "COORDONNEE_INVALIDE",
        x_column,
        "La coordonnée X n'est pas numérique.",
    )
    add_anomaly(
        anomalies,
        cleaned,
        invalid_y_format_mask,
        "COORDONNEE_INVALIDE",
        y_column,
        "La coordonnée Y n'est pas numérique.",
    )

    # Détection d'un mélange de référentiels : degrés WGS 84 dans un fichier Lambert-93.
    probable_wgs84_mask = detect_probable_wgs84(x, y, expected_crs)
    add_anomaly(
        anomalies,
        cleaned,
        probable_wgs84_mask,
        "SCR_PROBABLEMENT_INCORRECT",
        x_column,
        (
            "Les valeurs ressemblent à des coordonnées WGS 84 en degrés, alors que "
            f"le SCR attendu est {expected_crs.to_string()}."
        ),
    )

    # Transformation vers WGS 84 pour contrôler la zone d'usage géographique.
    longitude, latitude = transform_coordinates(
        x,
        y,
        expected_crs,
        CRS.from_epsg(4326),
    )
    cleaned["longitude_controle"] = longitude.round(7)
    cleaned["latitude_controle"] = latitude.round(7)

    valid_numeric_mask = x.notna() & y.notna()
    inside_expected_area_mask = is_inside_france_wgs84(longitude, latitude)
    probable_xy_swap_mask = detect_probable_xy_swap(x, y, expected_crs)
    out_of_expected_area_mask = (
        valid_numeric_mask
        & ~inside_expected_area_mask
        & ~probable_wgs84_mask
        & ~probable_xy_swap_mask
    )

    add_anomaly(
        anomalies,
        cleaned,
        probable_xy_swap_mask,
        "COORDONNEES_XY_INVERSEES",
        x_column,
        "L'inversion des coordonnées X et Y replace le point dans la zone attendue.",
    )
    add_anomaly(
        anomalies,
        cleaned,
        out_of_expected_area_mask,
        "COORDONNEES_HORS_DOMAINE",
        x_column,
        (
            "Après transformation depuis le SCR attendu, le point se situe hors de "
            "la France métropolitaine et de la Corse."
        ),
    )

    # Cohérence départementale simple.
    postal_department = cleaned["code_postal"].str[:2]
    insee_department = cleaned["code_insee"].str[:2]
    comparable_mask = (
        cleaned["code_postal"].str.fullmatch(POSTAL_CODE_RE, na=False)
        & cleaned["code_insee"].str.fullmatch(r"\d{5}", na=False)
        & ~postal_department.isin(["20", "97", "98"])
        & ~insee_department.isin(["20", "97", "98"])
    )
    inconsistent_department_mask = comparable_mask & (
        postal_department != insee_department
    )
    add_anomaly(
        anomalies,
        cleaned,
        inconsistent_department_mask,
        "INCOHERENCE_GEOGRAPHIQUE",
        "code_insee",
        "Le département du code postal diffère de celui du code INSEE.",
    )

    anomaly_columns = [
        "numero_ligne_source",
        "identifiant",
        "type_anomalie",
        "champ",
        "valeur",
        "message",
    ]
    anomaly_df = pd.DataFrame(anomalies, columns=anomaly_columns)
    if not anomaly_df.empty:
        anomaly_df = anomaly_df.sort_values(
            ["numero_ligne_source", "type_anomalie", "champ"], kind="stable"
        ).reset_index(drop=True)

    essential_cells = len(cleaned) * len(required_columns)
    present_cells = int(cleaned[list(required_columns)].notna().sum().sum())
    completeness_rate = (
        present_cells / essential_cells * 100 if essential_cells else 100.0
    )

    invalid_coordinate_mask = (
        invalid_coordinate_format_mask
        | probable_wgs84_mask
        | probable_xy_swap_mask
        | out_of_expected_area_mask
    )

    summary = QualitySummary(
        input_file="",
        expected_crs=expected_crs.to_string(),
        expected_crs_name=expected_crs.name,
        row_count=len(cleaned),
        column_count=len(cleaned.columns),
        anomaly_count=len(anomaly_df),
        rows_with_anomalies=(
            int(anomaly_df["numero_ligne_source"].nunique())
            if not anomaly_df.empty
            else 0
        ),
        duplicate_id_count=int(duplicate_id_mask.sum()),
        duplicate_record_count=int(duplicate_record_mask.sum()),
        missing_coordinate_count=int(missing_coordinates_mask.sum()),
        invalid_coordinate_count=int(invalid_coordinate_mask.sum()),
        suspected_wgs84_count=int(probable_wgs84_mask.sum()),
        suspected_xy_swap_count=int(probable_xy_swap_mask.sum()),
        out_of_expected_area_count=int(out_of_expected_area_mask.sum()),
        completeness_rate_pct=round(completeness_rate, 2),
    )
    return cleaned, anomaly_df, summary


def export_results(
    cleaned: pd.DataFrame,
    anomalies: pd.DataFrame,
    summary: QualitySummary,
    input_file: Path,
    output_dir: Path,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    cleaned.to_csv(
        output_dir / "donnees_nettoyees.csv", index=False, encoding="utf-8-sig"
    )
    anomalies.to_csv(
        output_dir / "anomalies.csv", index=False, encoding="utf-8-sig"
    )

    summary_dict = asdict(summary)
    summary_dict["input_file"] = str(input_file.resolve())
    with (output_dir / "synthese.json").open("w", encoding="utf-8") as handle:
        json.dump(summary_dict, handle, ensure_ascii=False, indent=2)


def main() -> int:
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s - %(message)s")

    x_column = normalize_column_name(args.x_column)
    y_column = normalize_column_name(args.y_column)
    required_columns = (
        "identifiant",
        "nom",
        "adresse",
        "code_postal",
        "code_insee",
        x_column,
        y_column,
    )

    try:
        expected_crs = parse_crs(args.expected_crs)
        df = load_and_prepare_csv(args.input_csv, args.separator, args.encoding)
        validate_columns(df, required_columns)
        cleaned, anomalies, summary = run_quality_checks(
            df,
            expected_crs,
            x_column,
            y_column,
        )
        export_results(cleaned, anomalies, summary, args.input_csv, args.output_dir)
    except (FileNotFoundError, ValueError, OSError) as exc:
        LOGGER.error("%s", exc)
        return 1

    LOGGER.info(
        "Contrôle terminé : %s lignes, %s anomalies sur %s lignes.",
        summary.row_count,
        summary.anomaly_count,
        summary.rows_with_anomalies,
    )
    LOGGER.info("SCR attendu : %s (%s)", summary.expected_crs, summary.expected_crs_name)
    LOGGER.info("Résultats enregistrés dans : %s", args.output_dir.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
