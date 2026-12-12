"""Phase 6A: read only pinned, previously published aggregate artifacts; no raw archive, no models."""
import argparse,hashlib,io,json,math,subprocess,zipfile
from pathlib import Path
CAT=Path("audit/local_weather_signatures/PHASE6A_ARTIFACT_CATALOG.json")
TRACKS=("rain","pressure","local","prediction","homogeneity")
REPO="anzthebest0-cpu/wawp-forecast-engine"
def catalog():
    x=json.loads(CAT.read_text())
    if set(x)!=set(TRACKS):raise ValueError("catalog tracks")
    return x
def parse_archive(raw,pin):
    if len(raw)!=pin["size"] or hashlib.sha256(raw).hexdigest()!=pin["sha"]:raise ValueError("artifact byte/hash mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        matches=[f for f in z.infolist() if f.filename==pin["file"]]
        if len(matches)!=1 or matches[0].file_size>5_000_000:raise ValueError("artifact member contract")
        x=json.loads(z.read(matches[0]))
    if x["schema"]!=pin["schema"]:raise ValueError("schema mismatch")
    return x
def fetch(pin):
    # Fixed public aggregate IDs only; no station secret or checkpoint access.
    raw=subprocess.check_output(["gh","api",f"repos/{REPO}/actions/artifacts/{pin['id']}/zip"],timeout=120)
    return parse_archive(raw,pin)
def rain(x,h):
    wet=[v for k,v in x["groups"].items() if k.endswith("|wet")]
    complete=sum(v["complete_61"] for v in wet);valid=sum(v["candidate_both_boundaries_valid"] for v in wet)
    if not 0<valid<=complete:raise ValueError("rain denominator")
    ep=h["counts"]["episodes"]["all"]
    return dict(accepted_minute_days=x["qc"]["accepted_days"],wet_complete_61=complete,wet_both_boundaries_valid=valid,internal_consistency=valid/complete,observed_hourly_rain_runs=ep["observed_runs"],complete_hourly_rain_runs=ep["complete_runs"],median_complete_duration_h=ep["complete_median_duration_h"],classification="internal_arithmetic_consistency_and_descriptive_hourly_episodes",limitation="No independent instrument timing, calibration or gauge confirmation; wet-hour QC is conditional on available complete windows. Hourly episodes are not independent events.")
def pressure(x):
    e=x["experiments"]["pooled_2021_24"];annual=[r for r in e["references"] if r["month"]==0]
    # Preserve actual reference semantics; summarize only the known pooled monthly fits if no annual key.
    monthly=[r for r in e["references"] if isinstance(r["month"],int) and 1<=r["month"]<=12]
    if not monthly:raise ValueError("no monthly tide references")
    matched=list(e["matched"].values())
    if not matched:raise ValueError("no exact-clock comparisons")
    err=max(abs(v["median_raw_minus_matched_hPa"]-v["median_residual_minus_matched_hPa"]) for v in matched)
    return dict(daily_harmonic_days=x["daily_harmonic_days"],monthly_S2_amplitude_hPa_range=[min(r["S2_amplitude_hPa"] for r in monthly),max(r["S2_amplitude_hPa"] for r in monthly)],monthly_S2_peak_WITA_range=[min(r["S2_first_peak_WITA_hour"] for r in monthly),max(r["S2_first_peak_WITA_hour"] for r in monthly)],exact_clock_median_difference_max_hPa=err,classification="descriptive_pressure_harmonic_and_matched_association",limitation="QNH is reduced pressure; exact clock matching cancels deterministic tide, not independent evidence that removal improves skill. Historical hourly harmonic method differs from minute-resolution relocation audit.")
def local(x):
    c=x["circulation"]["support"];d=x["disturbances"]["support"]
    return dict(complete_dry_days=c["complete_dry_days"],complete_wet_days=c["complete_wet_days"],matched_hourly_anchor_strong=d["matched_anchor_hourly_anchor_ge1.5mm"],matched_candidate_bin_strong=d["matched_anchor_experimental_first_wet_bin_ge1.5mm"],classification="exploratory_matched_surface_response",limitation="Matched control conditioning and overlapping samples do not estimate forecast skill. No physical sea-breeze or cold-pool identification. Wind exposure changes require separate regimes; earlier pooled findings not automatically homogeneous.")
def prediction(x):
    result={}
    for horizon in ("15","30","60"):
        t=x["horizons"][horizon]["targets"]["0.5"];test=t["test"];support=t["support"]["test"];base=test["state"]["brier"]
        if not base>0:raise ValueError("Brier baseline")
        models={}
        for k in ("pressure_raw","pressure_residual","wind","thermo","combined"):
            v=t["paired"][k];gain=base-test[k]["brier"]
            if not math.isclose(gain,v["brier_gain"],abs_tol=1e-12) or test[k]["n"]!=support["n"] or test[k]["events"]!=support["events"]:raise ValueError("paired comparison mismatch")
            models[k]=dict(relative_brier_gain_pct=100*gain/base,absolute_brier_gain=gain,ap_gain=v["ap_gain"],auc_gain=v["auc_gain"],nominal_7d_ci=v["block_7d"]["brier_gain"],nominal_14d_ci=v["block_14d"]["brier_gain"])
        result[horizon]=dict(test_issues=support["n"],positive_issues=support["events"],event_days=support["event_days"],state_brier=base,models=models)
    return dict(target_mm=.5,horizons=result,classification="exploratory_retrospective_skill_not_prospective",limitation="2026 repeatedly examined, overlapping targets, label availability conditioning, selection uses 2025. Baseline includes recent rain; independent gauge validation and simple persistence sensitivity pending. Nominal intervals are not multiplicity-adjusted.")
def homogeneity(x):
    c=x["seasonal_contrasts"];m=x["monthly"]
    return dict(accepted_utc_files=x["qc"]["accepted_utc_files"],unsupported_utc_headers=x["qc"]["unsupported_utc_headers"],comparison_2024_accepted_days=m["2024-09_1_22"]["accepted_local_days"]+m["2024-11_1_22"]["accepted_local_days"],qnh_seasonal_difference_hPa=c["QNH_daily_mean"]["relocation_year_minus_2026"],wind_zonal_seasonal_difference_kt=c["wind_u_kt"]["relocation_year_minus_2026"],classification="descriptive_exposure_regime_warning",limitation="Reported obstacle orientation uncertain; seasonal/interannual confounding, no causal correction. October 2025 transition flagged; no homogeneous pooled wind calibration.")
FUN={"rain":rain,"pressure":pressure,"local":local,"prediction":prediction,"homogeneity":homogeneity}
def review(track,load=fetch):
    pins=catalog()[track];data=FUN[track](*(load(p) for p in pins))
    return dict(schema="wawp-phase6a-track-v1",track=track,source_artifact_ids=[p["id"] for p in pins],source_zip_sha256=[p["sha"] for p in pins],evidence=data,new_raw_station_reads=0,new_atmospheric_bytes=0)
def synthesize(root):
    pins=catalog();rows={}
    for track in TRACKS:
        path=root/track/"review.json";x=json.loads(path.read_text())
        if x["schema"]!="wawp-phase6a-track-v1" or x["track"]!=track or x["source_artifact_ids"]!=[p["id"] for p in pins[track]] or x["source_zip_sha256"]!=[p["sha"] for p in pins[track]] or x["new_raw_station_reads"]!=0 or x["new_atmospheric_bytes"]!=0:raise ValueError("synthesis lineage")
        rows[track]=x
    rain=rows["rain"]["evidence"];pred=rows["prediction"]["evidence"]["horizons"];p=rows["pressure"]["evidence"];h=rows["homogeneity"]["evidence"]
    positive=all(pred[k]["models"]["pressure_raw"]["relative_brier_gain_pct"]>0 and pred[k]["models"]["pressure_raw"]["nominal_14d_ci"][0]>0 for k in pred)
    wind_tradeoff=all(pred[k]["models"]["wind"]["relative_brier_gain_pct"]<0 and pred[k]["models"]["wind"]["auc_gain"]>0 for k in pred)
    return dict(schema="wawp-phase6a-synthesis-v1",status="evidence_consolidated_no_promotion",reviews=rows,source_zip_bytes=sum(p["size"] for v in pins.values() for p in v),new_raw_station_reads=0,new_atmospheric_bytes=0,locked_pairs_accessed=0,assessment={"rain_internal_consistency":rain["internal_consistency"],"pressure_raw_positive_brier_gain_all_horizons_with_nominal_14d_intervals":positive,"wind_discrimination_probability_tradeoff_all_horizons":wind_tradeoff,"pressure_matched_tide_cancellation":p["exact_clock_median_difference_max_hPa"]<1e-9,"wind_exposure_stratification_required":True,"independent_forecast_skill_established":False},next_steps=["A: authorize one shared archive retrieval if new work is required; parallelize rainfall/pressure/wind QC and hourly/fixed-clock evaluations against an immutable staged input, not separate downloads","A: prioritize independent rainfall-label documentation; hourly target sensitivity, explicit persistence/no-rain-state baseline, reliability and regime-stratified verification","B: six-pair P6 remains explicit authorization gated; no locked atmospheric retrieval before final freeze","C: manuscript evidence table with favorable, null and adverse findings; prospective protocol frozen before new evaluation"],notes=["Five independent aggregate reviews joined only after all succeed. No refit or new scientific significance tests; existing artifact lineage preserved. No raw values, event dates, private manifests, credentials or new storage."])
def main():
    a=argparse.ArgumentParser();a.add_argument("--track",choices=TRACKS+("synthesis",),required=True);a.add_argument("--inputs",type=Path);a.add_argument("--out",type=Path,required=True);v=a.parse_args()
    x=synthesize(v.inputs) if v.track=="synthesis" else review(v.track)
    v.out.parent.mkdir(parents=True,exist_ok=True);v.out.write_text(json.dumps(x,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"schema":x["schema"],"track":v.track,"status":x.get("status","review_complete")},allow_nan=False))
if __name__=="__main__":main()
