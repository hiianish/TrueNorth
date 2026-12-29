# Raw 2023 NYC 311 data profile

- Rows profiled: **3,224,723**
- Columns: **44**
- Generated: 2026-12-29T02:49:47+00:00
- Source table: `D:\TrueNorth\project_b\data\cache\nyc311_2023.parquet`

## Real quality issues found

| Issue | Count | Rate | Method |
|---|---:|---:|---|
| Exact duplicate business rows (all core columns except unique_key) | 2,344 | 0.073% | MD5 over 15 core business columns excluding unique_key (hash includes nulls as a sentinel) |
| Unparseable or missing created_date | 0 | 0.000% | TRY_CAST(created_date AS TIMESTAMP) IS NULL |
| Unparseable non-empty closed_date | 0 | 0.000% | TRY_CAST(closed_date AS TIMESTAMP) IS NULL for non-empty closed_date |
| Date strings not in ISO YYYY-MM-DD form | 0 | 0.000% | regexp_matches(col, '^\d{4}-\d{2}-\d{2}') = false over created_date and closed_date |
| Closed date earlier than created date | 4,313 | 0.134% | closed_date < created_date after timestamp parsing |
| Missing latitude or longitude | 48,579 | 1.506% | latitude or longitude is null/empty |
| Latitude/longitude outside NYC bounding box | 0 | 0.000% | lat not in [40.477, 40.917] or lon not in [-74.259, -73.700] |
| ZIP inconsistent with the ZIP's majority borough | 1,842 | 0.057% | Majority borough per incident_zip (>=5 rows) over the full year; compare each row's borough |
| Descriptors shared across multiple Complaint Types / non-modal Complaint Type for a Descriptor | 288,419 | 9.054% | Group (complaint_type, descriptor); descriptors with >1 complaint type; count rows not using the descriptor's modal complaint type |
| Resolution Description contradicts Status | 88,431 | 2.742% | Status closed/resolved/completed + open-sounding resolution phrase, or open status + resolved/completed phrase |
| Phone numbers or emails in Descriptor / Resolution Description | 109,223 | 3.387% | Regex email and North-American-style phone patterns over descriptor + resolution_description |
| Agency-level null-rate anomalies (candidate null spikes) | 5 | n/a | Agency null rate vs global rate (agencies >= 1,000 rows; delta >= 0.15 and rate >= 0.15) |

## Examples

### Exact duplicate business rows (all core columns except unique_key)

- unique_key=58176530; created_date=2023-07-12T09:59:00.000; agency=DEP; complaint_type=Air Quality; descriptor=Air: Odor/Fumes, Vehicle Idling (AD3); incident_zip=10036; status=Closed
- unique_key=57777765; created_date=2023-06-01T15:30:00.000; agency=DSNY; complaint_type=Derelict Vehicles; descriptor=Derelict Vehicles; incident_zip=10462; status=Closed
- unique_key=57780407; created_date=2023-06-01T15:30:00.000; agency=DSNY; complaint_type=Derelict Vehicles; descriptor=Derelict Vehicles; incident_zip=10462; status=Closed
- unique_key=58181979; created_date=2023-07-12T09:59:00.000; agency=DEP; complaint_type=Air Quality; descriptor=Air: Odor/Fumes, Vehicle Idling (AD3); incident_zip=10036; status=Closed
- unique_key=57816400; created_date=2023-06-06T16:15:50.000; agency=DOB; complaint_type=Elevator; descriptor=Elevator - Single Device On Property/No Alternate Service; incident_zip=10468; status=Closed

### Unparseable or missing created_date

_No examples available._

### Unparseable non-empty closed_date

_No examples available._

### Date strings not in ISO YYYY-MM-DD form

_No examples available._

### Closed date earlier than created date

- unique_key=56426495; created_date=2023-01-03T09:34:00.000; closed_date=2022-12-30T09:34:00.000; agency=DOT; status=Pending; complaint_type=Street Light Condition
- unique_key=56426498; created_date=2023-01-03T09:37:00.000; closed_date=2022-12-30T09:37:00.000; agency=DOT; status=Pending; complaint_type=Street Light Condition
- unique_key=56426894; created_date=2023-01-03T09:42:00.000; closed_date=2022-12-30T09:42:00.000; agency=DOT; status=Pending; complaint_type=Street Light Condition
- unique_key=56426901; created_date=2023-01-03T09:40:00.000; closed_date=2022-12-30T09:39:00.000; agency=DOT; status=Pending; complaint_type=Street Light Condition
- unique_key=56427332; created_date=2023-01-03T09:58:00.000; closed_date=2022-12-30T09:58:00.000; agency=DOT; status=Pending; complaint_type=Street Light Condition

### Missing latitude or longitude

- unique_key=56408061; agency=DOT; complaint_type=Traffic Signal Condition; incident_zip=None; latitude=None; longitude=None
- unique_key=56412433; agency=DOT; complaint_type=Traffic Signal Condition; incident_zip=None; latitude=None; longitude=None
- unique_key=56412494; agency=NYPD; complaint_type=Noise - Residential; incident_zip=11236; latitude=None; longitude=None
- unique_key=56412512; agency=NYPD; complaint_type=Traffic; incident_zip=None; latitude=None; longitude=None
- unique_key=56412744; agency=DOT; complaint_type=Traffic Signal Condition; incident_zip=None; latitude=None; longitude=None

### Latitude/longitude outside NYC bounding box

_No examples available._

### ZIP inconsistent with the ZIP's majority borough

- unique_key=57091521; incident_zip=10463; borough=MANHATTAN; majority_borough=BRONX; agency=DEP; complaint_type=Noise
- unique_key=57628604; incident_zip=10463; borough=MANHATTAN; majority_borough=BRONX; agency=HPD; complaint_type=HEAT/HOT WATER
- unique_key=56549864; incident_zip=11370; borough=BRONX; majority_borough=QUEENS; agency=DPR; complaint_type=New Tree Request
- unique_key=57496841; incident_zip=11001; borough=Unspecified; majority_borough=QUEENS; agency=DCWP; complaint_type=Consumer Complaint
- unique_key=57497625; incident_zip=10463; borough=MANHATTAN; majority_borough=BRONX; agency=HPD; complaint_type=HEAT/HOT WATER

### Descriptors shared across multiple Complaint Types / non-modal Complaint Type for a Descriptor

- unique_key=56412518; complaint_type=Encampment; descriptor=N/A; agency=NYPD; created_date=2023-01-01T18:26:44.000
- unique_key=56412540; complaint_type=Panhandling; descriptor=N/A; agency=NYPD; created_date=2023-01-01T20:35:58.000
- unique_key=56412963; complaint_type=Taxi Complaint; descriptor=Driver Complaint - Passenger; agency=TLC; created_date=2023-01-02T00:38:40.000
- unique_key=56412973; complaint_type=Taxi Complaint; descriptor=Driver Complaint - Passenger; agency=TLC; created_date=2023-01-01T13:56:48.000
- unique_key=56412604; complaint_type=Noise - Helicopter; descriptor=Other; agency=EDC; created_date=2023-01-01T16:30:07.000

### Resolution Description contradicts Status

- unique_key=56412505; agency=HPD; status=Closed; resolution_description=The complaint you filed is a duplicate of a condition already reported by another tenant for a building-wide condition. The original complaint is still open. HPD may attempt to contact you to verify the correction of the condition or may conduct an inspection of your unit if the original complainant
- unique_key=56412515; agency=HPD; status=Closed; resolution_description=The complaint you filed is a duplicate of a condition already reported by another tenant for a building-wide condition. The original complaint is still open. HPD may attempt to contact you to verify the correction of the condition or may conduct an inspection of your unit if the original complainant
- unique_key=56412525; agency=HPD; status=Closed; resolution_description=The complaint you filed is a duplicate of a condition already reported by another tenant for a building-wide condition. The original complaint is still open. HPD may attempt to contact you to verify the correction of the condition or may conduct an inspection of your unit if the original complainant
- unique_key=56412555; agency=HPD; status=Closed; resolution_description=The complaint you filed is a duplicate of a condition already reported by another tenant for a building-wide condition. The original complaint is still open. HPD may attempt to contact you to verify the correction of the condition or may conduct an inspection of your unit if the original complainant
- unique_key=56412615; agency=HPD; status=Closed; resolution_description=The complaint you filed is a duplicate of a condition already reported by another tenant for a building-wide condition. The original complaint is still open. HPD may attempt to contact you to verify the correction of the condition or may conduct an inspection of your unit if the original complainant

### Phone numbers or emails in Descriptor / Resolution Description

- unique_key=56412539; agency=DOB; descriptor=Elevator - Single Device On Property/No Alternate Service; resolution_description=The Department of Buildings reviewed this complaint and closed it. If the problem still exists, please call 311 and file a new complaint. If you are outside of New York City, please call (212) NEW-YORK (212-639-9675).
- unique_key=56412602; agency=DEP; descriptor=Noise: Construction Before/After Hours (NM1); resolution_description=The Department of Environmental Protection (DEP) didn't observe a violation of the NYC Air or Noise Code at the time of inspection and couldn't issue a summons.  If the problem still exists, please go to nyc.gov/311 or call 311 to file a new Service Request. If you're outside of New York City, pleas
- unique_key=56412618; agency=DOB; descriptor=Elevator - Single Device On Property/No Alternate Service; resolution_description=The Department of Buildings reviewed this complaint and closed it. If the problem still exists, please call 311 and file a new complaint. If you are outside of New York City, please call (212) NEW-YORK (212-639-9675).
- unique_key=56412749; agency=DEP; descriptor=Noise: Construction Before/After Hours (NM1); resolution_description=The Department of Environmental Protection (DEP) didn't observe a violation of the NYC Air or Noise Code at the time of inspection and couldn't issue a summons.  If the problem still exists, please go to nyc.gov/311 or call 311 to file a new Service Request. If you're outside of New York City, pleas
- unique_key=56412771; agency=DEP; descriptor=Hydrant Running Full (WA4); resolution_description=The Department of Environment Protection inspected your complaint but could not find the problem you reported. If the condition persists, please call 311 (or 212-639-9675 if calling from a non-New York City area code) with more detailed information to submit a new complaint.

### Agency-level null-rate anomalies (candidate null spikes)

- agency=DHS; rows=47627; column=descriptor; agency_null_rate=0.8255191383039032; global_null_rate=0.012192675153803909; delta=0.8133264631500993
- agency=DHS; rows=47627; column=closed_date; agency_null_rate=0.42280639133264747; global_null_rate=0.01856035386605299; delta=0.4042460374665945
- agency=DHS; rows=47627; column=incident_zip; agency_null_rate=0.2583198605832826; global_null_rate=0.011945212038367327; delta=0.24637464854491528
- agency=EDC; rows=59127; column=resolution_description; agency_null_rate=0.23001336107023865; global_null_rate=0.01383436654869271; delta=0.21617899452154593
- agency=EDC; rows=59127; column=closed_date; agency_null_rate=0.23001336107023865; global_null_rate=0.01856035386605299; delta=0.21145300720418567

## Highest missingness columns

| Column | Null count | Null rate |
|---|---:|---:|
| `taxi_company_borough` | 3,222,882 | 99.94% |
| `road_ramp` | 3,217,526 | 99.78% |
| `bridge_highway_direction` | 3,212,612 | 99.62% |
| `due_date` | 3,212,246 | 99.61% |
| `vehicle_type` | 3,206,750 | 99.44% |
| `bridge_highway_name` | 3,201,475 | 99.28% |
| `bridge_highway_segment` | 3,201,468 | 99.28% |
| `taxi_pick_up_location` | 3,189,433 | 98.91% |
| `facility_type` | 3,012,980 | 93.43% |
| `descriptor_2` | 1,701,574 | 52.77% |
| `landmark` | 1,282,881 | 39.78% |
| `intersection_street_1` | 1,050,000 | 32.56% |
| `intersection_street_2` | 1,048,184 | 32.50% |
| `cross_street_1` | 917,339 | 28.45% |
| `cross_street_2` | 916,442 | 28.42% |

## Cardinalities

| Column | Distinct |
|---|---:|
| `agency` | 14 |
| `complaint_type` | 216 |
| `descriptor` | 1,055 |
| `status` | 7 |
| `borough` | 6 |
| `incident_zip` | 395 |
| `city` | 243 |
| `open_data_channel_type` | 5 |
