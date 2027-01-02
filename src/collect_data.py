import json
import time
import logging
from pathlib import Path
from datetime import datetime, timezone

import requests


# Project directories
PROJECT_ROOT = Path(__file__).resolve().parent.parent

SNAPSHOT_DIR = PROJECT_ROOT / "data" / "raw" / "snapshots"
LOG_DIR = PROJECT_ROOT / "logs"

SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)


# ArcGIS configuration
ARCGIS_URL = (
    "https://services3.arcgis.com/"
    "J7ZFXmR8rSmQ3FGf/arcgis/rest/services/"
    "gauges_2_view/FeatureServer/0/query"
)

WHERE_CLAUSE = "basin = 'Kelani Ganga'"

BATCH_SIZE = 1000

OUT_FIELDS = [
    "objectid",
    "globalid",
    "basin",
    "gauge",
    "water_level",
    "rain_fall",
    "CreationDate",
    "alertpull",
    "minorpull",
    "majorpull"
]


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(
            LOG_DIR / "data_collection.log",
            encoding="utf-8"
        ),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger(__name__)


def query_arcgis(params, method="GET"):

    if method == "POST":
        response = requests.post(
            ARCGIS_URL,
            data=params,
            timeout=60
        )
    else:
        response = requests.get(
            ARCGIS_URL,
            params=params,
            timeout=60
        )

    response.raise_for_status()

    result = response.json()

    if "error" in result:
        raise RuntimeError(result["error"])

    return result


def get_object_ids():

    params = {
        "where": WHERE_CLAUSE,
        "returnIdsOnly": "true",
        "f": "json"
    }

    result = query_arcgis(params)

    object_ids = sorted(
        set(result["objectIds"])
    )

    if not object_ids:
        raise RuntimeError(
            "No Kelani records returned."
        )

    logger.info(
        "Available Kelani records: %s",
        len(object_ids)
    )

    return object_ids


def download_records(object_ids):

    all_records = []

    for start in range(
        0, len(object_ids), BATCH_SIZE
    ):

        batch_ids = object_ids[
            start:start + BATCH_SIZE
        ]

        params = {
            "where": WHERE_CLAUSE,
            "objectIds": ",".join(
                map(str, batch_ids)
            ),
            "outFields": ",".join(OUT_FIELDS),
            "returnGeometry": "false",
            "f": "json"
        }

        result = query_arcgis(
            params,
            method="POST"
        )

        records = [
            feature["attributes"]
            for feature in result["features"]
        ]

        all_records.extend(records)

        logger.info(
            "Batch %s: %s records downloaded",
            start // BATCH_SIZE + 1,
            len(records)
        )

        time.sleep(1)

    return all_records


def validate_download(records, object_ids):

    downloaded_ids = [
        record["objectid"]
        for record in records
    ]

    missing_ids = (
        set(object_ids) - set(downloaded_ids)
    )

    unexpected_ids = (
        set(downloaded_ids) - set(object_ids)
    )

    duplicate_count = (
        len(downloaded_ids)
        - len(set(downloaded_ids))
    )

    if missing_ids:
        raise ValueError(
            f"Missing requested IDs: {len(missing_ids)}"
        )

    if unexpected_ids:
        raise ValueError(
            f"Unexpected IDs: {len(unexpected_ids)}"
        )

    if duplicate_count:
        raise ValueError(
            f"Duplicate IDs: {duplicate_count}"
        )

    if any(
        record.get("basin") != "Kelani Ganga"
        for record in records
    ):
        raise ValueError(
            "Unexpected river basin found."
        )

    logger.info(
        "Download validation passed."
    )



def save_snapshot(records):

    collected_at = datetime.now(timezone.utc)

    timestamp = collected_at.strftime(
        "%Y%m%dT%H%M%S%fZ"
    )

    file_path = SNAPSHOT_DIR / (
        f"kelani_{timestamp}.json"
    )

    snapshot = {
        "collected_at_utc": collected_at.isoformat(),
        "source": "arcgis",
        "source_url": ARCGIS_URL,
        "where": WHERE_CLAUSE,
        "record_count": len(records),
        "records": records
    }

    temporary_path = file_path.with_suffix(".tmp")

    with open(
        temporary_path,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            snapshot,
            file,
            indent=2,
            allow_nan=False
        )

    temporary_path.replace(file_path)

    logger.info(
        "Snapshot saved: %s",
        file_path
    )

    return file_path


def main():

    logger.info("=" * 50)
    logger.info("Kelani data collection started")

    try:

        object_ids = get_object_ids()

        records = download_records(
            object_ids
        )

        validate_download(
            records,
            object_ids
        )

        save_snapshot(records)

        logger.info(
            "Total records collected: %s",
            len(records)
        )

        logger.info(
            "Data collection completed successfully"
        )

        return 0

    except Exception:

        logger.exception(
            "Data collection failed"
        )

        return 1


if __name__ == "__main__":
    raise SystemExit(main())