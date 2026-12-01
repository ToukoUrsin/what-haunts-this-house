#!/usr/bin/env bash
# Fetch every public layer into data/raw/ (about 1.5 GB of JSON lines plus the 8.5 GB address database).
# Each layer writes OUT.jsonl, OUT.jsonl.meta.json (url, rows, fetched_at) and OUT.jsonl.log.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/raw
F="python3 scripts/fetch_arcgis.py"
EPA=https://services.arcgis.com/cJ9YHowT8TU7DUyn/ArcGIS/rest/services
get() { local url="$1" out="$2"; shift 2; $F "$url" "data/raw/$out" "$@" > "data/raw/$out.meta.json" 2> "data/raw/$out.log"; }
get "$EPA/UST_Finder_Feature_Layer_2/FeatureServer/1" lust.jsonl \
  --fields 'OBJECTID,LUST_ID,Name,Address,City,State,Latitude,Longitude,Coordinate_Source,Address_Match_Type,Reported_Date,Status,Substance,Closed_With_Residual_Contaminat' &
get "$EPA/Superfund_National_Priorities_List_(NPL)_Sites_with_Status_Information/FeatureServer/0" npl.jsonl --fields '*' &
get "$EPA/FAC_Superfund_Site_Boundaries_EPA_Public/FeatureServer/0" npl_boundaries.jsonl --fields '*' --geometry &
get "https://services7.arcgis.com/n1YM8pTrFmm7L4hs/ArcGIS/rest/services/FUDS_Data/FeatureServer/1" fuds_points.jsonl --fields '*' &
get "https://services7.arcgis.com/n1YM8pTrFmm7L4hs/ArcGIS/rest/services/FUDS_Data/FeatureServer/3" fuds_mrs.jsonl --fields '*' --geometry &
get "https://services.arcgis.com/v01gqwM5QqNysAAi/ArcGIS/rest/services/US_Documented_Unplugged_Orphaned_Oil_and_Gas_Well_Dataset/FeatureServer/0" wells.jsonl \
  --fields 'OBJECTID,record_key,state,county,well_name,well_number,type,status,latitude,longitude,source,data_file_date' &
get "$EPA/Geologic_Radon_Potential_Map_of_the_United_States/FeatureServer/0" radon.jsonl --fields 'OBJECTID,AREANAME,DESCRIPTIO,GRP,RI,STATE' --geometry &
# US DOT National Address Database (release 24), only for the proof sample. Deflate64 zip: read it with 7z.
[ -f data/raw/nad.zip ] || curl -sL -o data/raw/nad.zip 'https://data.transportation.gov/download/fc2s-wawr/application/x-zip-compressed' &
wait
echo "fetched into data/raw/"
