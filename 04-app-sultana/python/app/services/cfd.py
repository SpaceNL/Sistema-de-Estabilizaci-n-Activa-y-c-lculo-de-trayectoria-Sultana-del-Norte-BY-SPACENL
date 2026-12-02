"""Public CFD API: SU2-only execution and unchanged flight-history contracts."""
from app.services.cfd_contract import (
    CANARD_ZONE_BOXES, CanardMotionInterval, CfdCaseRequest, CfdFrame, CfdResult,
    CfdRunFailure, ExecutionBackend, PRIMARY_MODEL_STL, SnapshotSelection,
    _force_stability_ratio, _validate_request, _vector_at, _vector_magnitude,
    detect_canard_motion_intervals, moist_air_density, recovery_force_from_cds,
    schedule_for_motion_interval, select_execution_backend, select_flight_phase_snapshots,
    select_representative_snapshots, speed_schedule_for_motion_interval,
    validate_canard_zone_boxes, vector_schedule_for_motion_interval,
)
from app.services.su2_case import (
    cfd_failure_detail, cfd_phase_from_log_line, export_result_bundle,
    parse_result, prepare_case, run_case, su2_config,
)
from app.services.su2_runtime import Su2Status, su2_status
